# infrastructure/host

Scripts that run on the Raspberry Pi **host**, not in a container. Owner: infra-devops.
Everything here is UNTESTED on a real Pi until the items in docs/hardware-checklist.md are confirmed.

## Wi-Fi control (systemd + nmcli)
`vimpac-wifi.socket` + `vimpac-wifi@.service` + `vimpac-wifi-handler.sh`

- The API (in the `app` container) talks to `/run/vimpac/wifi.sock` (bind-mounted directory, not `/`).
- The handler accepts only `STATUS`, `SCAN`, `CONNECT<TAB>ssid<TAB>password`. No free shell, no other command.
- The password travels only through the socket and nmcli's stdin: never argv, never logged, never returned.
- Mode: connect to an existing network. Hotspot is a stretch goal (docs/architecture/mvp.md section 8).

Manual install (run on the Pi as root; review first):
```text
groupadd --system --gid 10001 vimpac            # must match the container gid
install -D -m 0755 vimpac-wifi-handler.sh /usr/local/lib/vimpac/vimpac-wifi-handler.sh
install -D -m 0644 vimpac-tmpfiles.conf /etc/tmpfiles.d/vimpac.conf
install -D -m 0644 vimpac-wifi.socket /etc/systemd/system/vimpac-wifi.socket
install -D -m 0644 vimpac-wifi@.service /etc/systemd/system/vimpac-wifi@.service
systemd-tmpfiles --create /etc/tmpfiles.d/vimpac.conf   # /run/vimpac root:vimpac 0750 (also applied at boot)
ls -ld /run/vimpac                                      # expect: drwxr-x--- root vimpac
systemctl daemon-reload && systemctl enable --now vimpac-wifi.socket
```
Quick check (needs `socat`, TBD): `printf 'STATUS\n' | socat - UNIX-CONNECT:/run/vimpac/wifi.sock`

## Clock fallback (no RTC battery, NTP blocked)
`vimpac-timesync.timer` + `vimpac-timesync.service` + `vimpac-timesync.sh` (installed by setup-pi.sh, step 6)

- Without an RTC battery the Pi restarts from the last saved time after every power cut. NTP fixes that within
  seconds, unless the network blocks UDP 123; then the clock stays days behind and every HTTPS request (git, Docker
  pulls) fails with "certificate is not yet valid".
- 45 s after boot and every 10 min, while NTP is NOT synchronised, the script reads the `Date` header of several
  sites over plain HTTP and sets the clock only if at least 2 agree within 2 min, and only FORWARD.
  Reasons and risks: docs/decisions/0012-http-time-fallback.md. Logic tests: `bash scripts/test-timesync.sh`.
- Check: `systemctl list-timers vimpac-timesync.timer` and `journalctl -u vimpac-timesync -b`
- Run once now: `sudo systemctl start vimpac-timesync.service`

## I2C
`enable-i2c.sh` enables I2C and prints `i2cdetect -y 1`. Record the real address, device path and group in
docs/hardware-checklist.md, then set `group_add` in infrastructure/docker-compose.yml.
