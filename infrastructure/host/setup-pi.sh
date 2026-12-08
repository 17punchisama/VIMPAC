#!/usr/bin/env bash
# One-time Pi setup after `git clone`. Run on the Pi HOST as root:  sudo bash infrastructure/host/setup-pi.sh
# Idempotent: safe to run again. UNTESTED on a real Pi until docs/hardware-checklist.md is confirmed.
#
# What it does (nothing here starts the dashboard; that is `bash scripts/lan.sh up`):
#   1. checks NetworkManager and Docker Compose (>= 2.24.4), installs avahi-daemon and i2c-tools
#   2. enables I2C and writes the host i2c group id to .env (I2C_GID)
#   3. creates the group `vimpac` (gid 10001) and installs the host Wi-Fi status service (systemd socket)
#   4. sets the hostname to `vimpac` so http://vimpac.local works on ANY network (mDNS)
#   5. creates a fallback hotspot profile (lower priority than every saved Wi-Fi): the Pi joins a known Wi-Fi when it
#      sees one, otherwise it starts its own hotspot at 10.42.0.1, and http://vimpac.local still works there
#   6. does NOT bring the hotspot up now (that would cut off an SSH session running over Wi-Fi)
#   7. installs the clock fallback timer: no RTC battery + a network that blocks NTP leaves the clock days behind
#      and Docker pulls fail on "certificate not yet valid" (docs/decisions/0012-http-time-fallback.md)
#
# Secrets: the hotspot password is read without echo, written only into a root-only NetworkManager keyfile (mode 600),
# never put in argv, never printed, never stored in the repo.
set -euo pipefail
umask 077

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
HOTSPOT_CON="VIMPAC-Hotspot"
HOTSPOT_IP="10.42.0.1/24"
bs='\'  # one backslash: refused in the SSID and password (keyfile escaping)

say()  { printf '\n== %s\n' "$*"; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" = "0" ] || die "run as root: sudo bash infrastructure/host/setup-pi.sh"
command -v nmcli >/dev/null || die "NetworkManager (nmcli) not found. Raspberry Pi OS Bookworm uses it by default."
command -v docker >/dev/null || die "Docker not found. Install it first (see docs/pi-setup.md step 2)."

ver=$(docker compose version --short 2>/dev/null || true)
[ -n "$ver" ] || die "'docker compose' plugin not found (see docs/pi-setup.md step 2)."
if [ "$(printf '%s\n2.24.4\n' "${ver#v}" | sort -V | head -n1)" != "2.24.4" ]; then
  die "Docker Compose $ver is too old; 2.24.4 or newer is required (the compose files use !reset / !override)."
fi

say "1/7 packages"
DEBIAN_FRONTEND=noninteractive apt-get install -y avahi-daemon i2c-tools >/dev/null
systemctl enable --now avahi-daemon >/dev/null

say "2/7 I2C"
if command -v raspi-config >/dev/null; then raspi-config nonint do_i2c 0; fi
modprobe i2c-dev 2>/dev/null || true
getent group i2c >/dev/null || die "no 'i2c' group on this system (enable I2C, reboot, run again)"
i2c_gid=$(getent group i2c | cut -d: -f3)
env_file="$repo/.env"
[ -f "$env_file" ] || { cp "$repo/.env.example" "$env_file"; chmod 600 "$env_file"; chown --reference="$repo" "$env_file"; }
if grep -q '^I2C_GID=' "$env_file"; then sed -i "s/^I2C_GID=.*/I2C_GID=$i2c_gid/" "$env_file"; else echo "I2C_GID=$i2c_gid" >>"$env_file"; fi
echo "I2C_GID=$i2c_gid written to $env_file"
[ -e /dev/i2c-1 ] || echo "NOTE: /dev/i2c-1 does not exist yet; reboot once, then check: i2cdetect -y 1 (MPU6050 is usually 0x68)"

say "3/7 host Wi-Fi status service"
getent group vimpac >/dev/null || groupadd --system --gid 10001 vimpac
install -D -m 0755 "$here/vimpac-wifi-handler.sh" /usr/local/lib/vimpac/vimpac-wifi-handler.sh
install -D -m 0644 "$here/vimpac-tmpfiles.conf" /etc/tmpfiles.d/vimpac.conf
install -D -m 0644 "$here/vimpac-wifi.socket" /etc/systemd/system/vimpac-wifi.socket
install -D -m 0644 "$here/vimpac-wifi@.service" /etc/systemd/system/vimpac-wifi@.service
systemd-tmpfiles --create /etc/tmpfiles.d/vimpac.conf
systemctl daemon-reload
systemctl enable --now vimpac-wifi.socket >/dev/null

say "4/7 hostname -> vimpac (http://vimpac.local)"
hostnamectl set-hostname vimpac
if ! grep -q '127.0.1.1[[:space:]]*vimpac' /etc/hosts; then
  sed -i '/^127\.0\.1\.1/d' /etc/hosts
  echo "127.0.1.1 vimpac" >>/etc/hosts
fi

say "5/7 fallback hotspot ($HOTSPOT_CON)"
# Phones that ask DNS for vimpac.local (Android does) get the Pi's own address while on the hotspot.
install -d -m 0755 /etc/NetworkManager/dnsmasq-shared.d
printf 'address=/vimpac.local/%s\n' "${HOTSPOT_IP%/*}" >/etc/NetworkManager/dnsmasq-shared.d/vimpac.conf
chmod 0644 /etc/NetworkManager/dnsmasq-shared.d/vimpac.conf

ssid="${HOTSPOT_SSID:-}"
if nmcli -t -f NAME connection show | grep -qx "$HOTSPOT_CON"; then
  echo "$HOTSPOT_CON already exists: kept as is (delete it with 'nmcli connection delete $HOTSPOT_CON' to recreate)"
else
  [ -n "$ssid" ] || read -r -p "Hotspot name (SSID, 1-32 chars) [Vimpac]: " ssid
  ssid=${ssid:-Vimpac}
  [[ ${#ssid} -le 32 && "$ssid" != *[[:cntrl:]]* && "$ssid" != *"$bs"* ]] || die "invalid SSID (no control characters or backslash)"
  pass="${HOTSPOT_PASSWORD:-}"
  if [ -z "$pass" ]; then
    read -r -s -p "Hotspot password (8-63 chars, not shown; just press Enter to generate a strong random one): " pass; echo
    if [ -z "$pass" ]; then
      # 16 letters/digits (~95 bits). Shown ONCE below because the dashboard runs over plain http: the hotspot
      # password is the first barrier (docs/decisions/0009-lan-hotspot-mode.md).
      pass=$( (set +o pipefail; LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16) )
      generated=1
      gen_pass=$pass
    else
      read -r -s -p "Again: " pass2; echo
      [ "$pass" = "$pass2" ] || die "passwords differ"
    fi
  fi
  [[ ${#pass} -ge 8 && ${#pass} -le 63 && "$pass" != *[[:cntrl:]]* && "$pass" != *"$bs"* ]] || die "password must be 8-63 printable characters, no backslash"
  uuid=$(cat /proc/sys/kernel/random/uuid)
  f="/etc/NetworkManager/system-connections/$HOTSPOT_CON.nmconnection"
  # Keyfile, root only: the password never appears in argv or in a log.
  cat >"$f" <<EOF
[connection]
id=$HOTSPOT_CON
uuid=$uuid
type=wifi
interface-name=wlan0
autoconnect=true
# Lower than the default 0 of every saved Wi-Fi: a known network wins, the hotspot is the fallback.
autoconnect-priority=-10

[wifi]
mode=ap
ssid=$ssid
band=bg

[wifi-security]
key-mgmt=wpa-psk
psk=$pass

[ipv4]
method=shared
address1=$HOTSPOT_IP

[ipv6]
method=ignore
EOF
  chmod 600 "$f"
  unset pass pass2 gen_pass
  nmcli connection reload
  echo "created $HOTSPOT_CON (not started now)"
  if [ "${generated:-0}" = "1" ]; then
    echo "Hotspot name: $ssid"
    echo "Hotspot password (shown once, write it down; it is kept only in the root-only NetworkManager file): $gen_pass"
  fi
fi
if nmcli -t -f NAME connection show | grep -qx 'Pi5-Control'; then
  echo "NOTE: the old hotspot profile 'Pi5-Control' still exists. To avoid two hotspots run: nmcli connection modify Pi5-Control connection.autoconnect no"
fi

say "6/7 clock fallback (vimpac-timesync.timer)"
install -D -m 0755 "$here/vimpac-timesync.sh" /usr/local/lib/vimpac/vimpac-timesync.sh
install -D -m 0644 "$here/vimpac-timesync.service" /etc/systemd/system/vimpac-timesync.service
install -D -m 0644 "$here/vimpac-timesync.timer" /etc/systemd/system/vimpac-timesync.timer
systemctl daemon-reload
timedatectl set-ntp true || true # NTP stays the first choice; the timer only acts while it is not synchronised
systemctl enable --now vimpac-timesync.timer >/dev/null
systemctl start vimpac-timesync.service || true
timedatectl | grep -E 'Local time|System clock synchronized' || true

say "7/7 done"
cat <<EOF
Next (see docs/pi-setup.md):
  - stop the OLD web app (webapp.py / port 5000) if it autostarts
  - bash scripts/lan.sh up            (builds the image, then starts it; it comes back by itself at every power-up)
  - bash scripts/lan.sh create-user <name>
  - reboot once, then open http://vimpac.local
EOF
