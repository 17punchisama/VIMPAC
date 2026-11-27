#!/usr/bin/env bash
# Enable I2C on the Pi HOST and show what the bus sees. Run on the Pi as root. UNTESTED.
# TBD: confirm on the real Pi (raspi-config availability, bus number, MPU6050 address).
# Results go into docs/hardware-checklist.md. Do not assume them.
set -euo pipefail

if ! command -v raspi-config >/dev/null; then
  echo "raspi-config not found: enable I2C manually (dtparam=i2c_arm=on) and reboot" >&2
  exit 1
fi
raspi-config nonint do_i2c 0          # 0 = enable
modprobe i2c-dev || true
ls -l /dev/i2c-* || echo "no /dev/i2c-* yet: a reboot may be required"
if command -v i2cdetect >/dev/null; then
  i2cdetect -y 1
else
  echo "i2c-tools missing (apt install i2c-tools) to run: i2cdetect -y 1"
fi
getent group i2c || echo "no 'i2c' group found"
