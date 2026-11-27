#!/usr/bin/env bash
# Host Wi-Fi handler: runs once per socket connection (see vimpac-wifi.socket). Runs on the Pi HOST, not in a container.
# Accepts ONLY these single-line commands on stdin (tab separated), nothing else is ever executed:
#   STATUS
#   SCAN
#   CONNECT<TAB>ssid<TAB>password
# Mode: connect to an existing network only. Hotspot is a stretch goal and not implemented.
# Security: no `set -x`; the password is never put in argv, logged or echoed; input is validated.
# STATUS: UNTESTED on a real Pi. TBD: confirm NetworkManager is in use and that `nmcli --ask` reads the
# password from stdin on the Pi's NetworkManager version (docs/hardware-checklist.md).
set -uo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin

reply() { printf '%s\n' "$1"; }
fail()  { reply "ERR $1"; exit 0; }

IFS=$'\t' read -r -t 10 cmd ssid pass || fail "bad request"
# Strip a trailing CR so a client writing CRLF still works.
cmd=${cmd%$'\r'}; pass=${pass%$'\r'}

valid_text() { # no control characters
  [[ "$1" != *[[:cntrl:]]* ]]
}

case "$cmd" in
  STATUS)
    # Fields: STATE, CONNECTION (SSID). Never prints keys or passwords.
    out=$(nmcli -t -f GENERAL.STATE,GENERAL.CONNECTION device show wlan0 2>/dev/null) || fail "unavailable"
    reply "OK"
    printf '%s\n' "$out"
    ;;
  SCAN)
    out=$(nmcli -t -f SSID,SIGNAL,SECURITY device wifi list --rescan yes 2>/dev/null) || fail "unavailable"
    reply "OK"
    printf '%s\n' "$out"
    ;;
  CONNECT)
    [[ -n "${ssid:-}" && ${#ssid} -le 32 ]] || fail "invalid ssid"
    valid_text "$ssid" || fail "invalid ssid"
    [[ "$ssid" != -* ]] || fail "invalid ssid"
    [[ ${#pass} -ge 8 && ${#pass} -le 63 ]] || fail "invalid password"
    valid_text "$pass" || fail "invalid password"
    # Password goes through stdin, never argv. Output is discarded so nothing sensitive can leak.
    if printf '%s\n' "$pass" | nmcli --ask device wifi connect "$ssid" >/dev/null 2>&1; then
      reply "OK"
    else
      fail "connect failed"
    fi
    ;;
  *)
    fail "unknown command"
    ;;
esac
