# Putting it on a server

One small Ubuntu 24.04 server is enough: 1 processor, 1 GB of memory. Everything the app stores is in `/var/lib/call-around`.

1. Create the server with an ssh key. Open ports 80 and 443 to everyone, and port 22. On Oracle Cloud that is an ingress rule in the subnet's security list; `setup.sh` opens the ports on the server itself.
2. Point a host name at its public address. With [DuckDNS](https://www.duckdns.org) that is one form: choose a name, enter the address, save.
3. On the server:

   ```
   curl -fsSLO https://raw.githubusercontent.com/ouroboros-labs45/call-around/main/deploy/setup.sh
   sudo bash setup.sh your-name.duckdns.org
   ```

   Use a Sarvam key made only for this app, not one you use elsewhere: whoever owns the server can read everything on it. Delete the key at dashboard.sarvam.ai when the app comes down, or at once if anything looks wrong.

   The script asks for the key once, and keeps it in `/etc/call-around/env`, which only root can read. It ends with a list of checks.
4. `sudo bash /opt/call-around/deploy/check.sh restart` kills the app and checks that it comes back. Then `sudo reboot`, wait a minute, and run `check.sh` again.

| To | Run |
|---|---|
| update to the latest version | `sudo bash /opt/call-around/deploy/setup.sh` |
| switch calls off, or on again | `cd /opt/call-around && sudo -u callaround STATE_DIR=/var/lib/call-around .venv/bin/python -m caller.visitors off` |
| see what it is doing | `journalctl -u call-around -f` |
| change the daily limit | edit `DAILY_RUPEES` in `/etc/call-around/env`, then `sudo systemctl restart call-around` |
| remove all stored searches | `sudo systemctl stop call-around; sudo rm -rf /var/lib/call-around/*; sudo systemctl start call-around` |

## Limits

Each visitor has a private session, 3 searches and 1 voice link a day. Everything is deleted after 24 hours, or at once when they ask. All visitors together can spend `DAILY_RUPEES` a day (30 unless you change it); after that the app shows the recorded example until midnight, Indian time.

## In a container

`docker build -f deploy/Dockerfile .` makes an image for hosts that run containers. They must handle https and WebSockets. Where the disk is not kept, searches and today's counts are lost at every restart, so set a low limit on the Sarvam account as well.
