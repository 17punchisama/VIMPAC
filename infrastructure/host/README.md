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
install -m 0755 vimpac-wifi-handler.sh /usr/local/lib/vimpac/vimpac-wifi-handler.sh
install -m 0644 vimpac-wifi.socket vimpac-wifi@.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now vimpac-wifi.socket
```
Quick check (needs `socat`, TBD): `printf 'STATUS\n' | socat - UNIX-CONNECT:/run/vimpac/wifi.sock`

## I2C
`enable-i2c.sh` enables I2C and prints `i2cdetect -y 1`. Record the real address, device path and group in
docs/hardware-checklist.md, then set `group_add` in infrastructure/docker-compose.yml.
