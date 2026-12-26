#!/bin/bash
# Checks the running server. Changes nothing, except that `check.sh restart` kills the app once to see it come back.
HOST_NAME=$(cat /etc/call-around/host)
bad=0
check() { if "${@:2}" &>/dev/null; then echo "ok    $1"; else echo "FAILS $1"; bad=1; fi; }
app_answers() { curl -fsS -m 5 --retry 12 --retry-delay 1 --retry-all-errors http://127.0.0.1:8000/healthz; }
if [ "${1:-}" = restart ]; then
    systemctl kill -s KILL call-around; sleep 4
fi
check "the app answers" app_answers
check "it runs as its own user" test "$(ps -o user= -p "$(systemctl show -p MainPID --value call-around)")" = callaround
check "that user has no sudo" bash -c '! sudo -l -U callaround 2>/dev/null | grep -q "may run"'
check "only root can read the key" test "$(stat -c '%a %U' /etc/call-around/env)" = "600 root"
check "the app is not open to the internet itself" bash -c '! ss -Hltn | grep -E "(0\.0\.0\.0|\*|\[::\]):800[01]"'
check "it starts by itself after a reboot" systemctl is-enabled call-around caddy call-around-health.timer
check "automatic updates are on" systemctl is-enabled unattended-upgrades
check "https works at https://$HOST_NAME" curl -fsS -m 10 --retry 6 --retry-delay 5 --retry-all-errors "https://$HOST_NAME/healthz"
exit $bad
