#!/bin/bash
# Sets up Call Around on one Ubuntu 24.04 server (1 GB of memory is enough). Safe to run again: it updates the app and keeps the data.
#   sudo bash setup.sh <host name>          for example: sudo bash setup.sh something.duckdns.org
#   sudo BRANCH=<name> bash setup.sh ...    another branch than main
set -euo pipefail
HOST_NAME=${1:-$(cat /etc/call-around/host 2>/dev/null || true)}
REPO=${REPO:-https://github.com/ouroboros-labs45/call-around.git}
BRANCH=${BRANCH:-main}
CODE=/opt/call-around ENV=/etc/call-around/env STATE=/var/lib/call-around

[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
[[ $HOST_NAME =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] || { echo "Give the host name: sudo bash setup.sh something.duckdns.org"; exit 1; }
. /etc/os-release
[ "$ID" = ubuntu ] && [ "${VERSION_ID%%.*}" -ge 24 ] || { echo "This needs Ubuntu 24.04 or newer."; exit 1; }
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a

echo "== Memory"
if [ "$(awk '/MemTotal/ {print $2}' /proc/meminfo)" -lt 2000000 ] && ! swapon --show | grep -q . ; then
    fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile
    grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "== Packages"
apt-get -qq update
apt-get -qqy install python3-venv git curl gpg unattended-upgrades debian-keyring debian-archive-keyring apt-transport-https > /dev/null
if [ ! -s /etc/apt/sources.list.d/caddy-stable.list ]; then
    curl -1fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt -o /etc/apt/sources.list.d/caddy-stable.list
    chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
fi
apt-get -qq update
apt-get -qqy install caddy > /dev/null

echo "== Automatic security updates, with a restart at 04:30 when one is needed"
cat > /etc/apt/apt.conf.d/52call-around <<'X'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Origins-Pattern { "site=dl.cloudsmith.io"; };
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
X
timedatectl set-timezone Asia/Kolkata 2>/dev/null || ln -sf /usr/share/zoneinfo/Asia/Kolkata /etc/localtime

echo "== Firewall: ssh, http and https only"
if [ -s /etc/iptables/rules.v4 ]; then          # Oracle's Ubuntu comes with its own rules, which ufw would break
    for tables in iptables ip6tables; do
        for port in 80 443; do
            $tables -C INPUT -p tcp --dport $port -j ACCEPT 2>/dev/null || $tables -I INPUT 1 -p tcp --dport $port -j ACCEPT
        done
    done
    netfilter-persistent save > /dev/null
else
    apt-get -qqy install ufw > /dev/null
    ufw default deny incoming > /dev/null
    for port in 22 80 443; do ufw allow $port/tcp > /dev/null; done
    ufw --force enable > /dev/null
fi

echo "== The app's own user: no password, no login, no sudo"
id callaround &>/dev/null || useradd --system --home-dir $STATE --shell /usr/sbin/nologin callaround
install -d -o callaround -g callaround -m 700 $STATE
install -d -o root -g root -m 700 /etc/call-around

echo "== The app"
if [ -d $CODE/.git ]; then
    git -C $CODE fetch -q --depth 1 origin "$BRANCH" && git -C $CODE checkout -q --detach FETCH_HEAD
else
    git clone -q --depth 1 --branch "$BRANCH" "$REPO" $CODE
fi
[ -x $CODE/.venv/bin/python ] || python3 -m venv $CODE/.venv
$CODE/.venv/bin/pip install -q --disable-pip-version-check -r $CODE/requirements.txt

echo "== Settings"
if [ ! -s $ENV ]; then
    [ -n "${SARVAM_API_KEY:-}" ] || read -rsp "Sarvam key (not shown while you type): " SARVAM_API_KEY; echo
    (umask 077; cat > $ENV <<X
SARVAM_API_KEY=$SARVAM_API_KEY
LIVE=1
DAILY_RUPEES=30
X
    )
fi
chmod 600 $ENV
echo "$HOST_NAME" > /etc/call-around/host
sed "s/HOST_NAME/$HOST_NAME/g" $CODE/deploy/Caddyfile > /etc/caddy/Caddyfile
sed "s/HOST_NAME/$HOST_NAME/g" $CODE/deploy/call-around.service > /etc/systemd/system/call-around.service
cp $CODE/deploy/call-around-health.service $CODE/deploy/call-around-health.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q call-around call-around-health.timer caddy
systemctl restart call-around
systemctl restart caddy call-around-health.timer

echo "== Checks"
bash $CODE/deploy/check.sh
