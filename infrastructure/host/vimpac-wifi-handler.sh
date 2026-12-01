#!/usr/bin/env bash
# Host Wi-Fi handler: runs once per socket connection (see vimpac-wifi.socket). Runs on the Pi HOST, not in a container.
# Accepts ONLY these single-line commands on stdin (tab separated), nothing else is ever executed:
#   STATUS                          state + connection of wlan0
#   INFO                            hostname, IP, signal, hotspot state (KEY:value lines)
#   SCAN                            nearby networks (SSID:SIGNAL:SECURITY)
#   SAVED                           saved Wi-Fi client profiles (NAME:ACTIVE:TIMESTAMP), hotspot profiles excluded
#   CONNECT<TAB>ssid<TAB>password   join a network (password empty = open network)
#   UP<TAB>profile                  switch to a saved Wi-Fi client profile
#   HOTSPOT<TAB>on|off              start / stop the Pi's own hotspot (profile VIMPAC-Hotspot)
# CONNECT, UP and HOTSPOT answer OK at once and act about a second later in the background, because they cut
# the connection the caller is using (the browser would never see an answer). The unit uses KillMode=process so
# the background job survives the end of this handler.
# Security: no `set -x`; the password is never put in argv, logged or echoed; input is validated.
# UNTESTED on a real Pi. TBD: confirm `nmcli --ask` reads the password from stdin on the Pi's NetworkManager version.
set -uo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
IFACE=wlan0
HOTSPOT_CON="VIMPAC-Hotspot"

reply() { printf '%s\n' "$1"; }
fail()  { reply "ERR $1"; exit 0; }

IFS=$'\t' read -r -t 10 cmd arg1 arg2 || fail "bad request"
# Strip a trailing CR so a client writing CRLF still works.
cmd=${cmd%$'\r'}; arg1=${arg1%$'\r'}; arg2=${arg2%$'\r'}

valid_text() { # no control characters
  [[ "$1" != *[[:cntrl:]]* ]]
}

# detach <command...>: run later, in the background, without stdin/stdout.
detach() {
  ( sleep 1; "$@" ) </dev/null >/dev/null 2>&1 &
}

is_client_profile() { # $1 = profile name: an existing Wi-Fi profile that is not an access point
  local t m
  t=$(nmcli -g connection.type connection show id "$1" 2>/dev/null) || return 1
  [[ "$t" == "802-11-wireless" ]] || return 1
  m=$(nmcli -g 802-11-wireless.mode connection show id "$1" 2>/dev/null) || return 1
  [[ "$m" != "ap" ]]
}

case "$cmd" in
  STATUS)
    # Fields: STATE, CONNECTION (SSID). Never prints keys or passwords.
    out=$(nmcli -t -f GENERAL.STATE,GENERAL.CONNECTION device show "$IFACE" 2>/dev/null) || fail "unavailable"
    reply "OK"
    printf '%s\n' "$out"
    ;;
  INFO)
    host=$(hostname 2>/dev/null || true)
    ip=$(nmcli -g IP4.ADDRESS device show "$IFACE" 2>/dev/null | cut -d/ -f1 | head -n1)
    sig=$(nmcli -t -f IN-USE,SIGNAL device wifi list ifname "$IFACE" 2>/dev/null | awk -F: '$1=="*"{print $2; exit}')
    hs_ssid=$(nmcli -g 802-11-wireless.ssid connection show id "$HOTSPOT_CON" 2>/dev/null || true)
    hs_on=no
    nmcli -t -f NAME,ACTIVE connection show 2>/dev/null | grep -qx "$HOTSPOT_CON:yes" && hs_on=yes
    hs_ip=$(nmcli -g ipv4.addresses connection show id "$HOTSPOT_CON" 2>/dev/null | cut -d/ -f1 | head -n1)
    reply "OK"
    printf 'HOSTNAME:%s\nIP:%s\nSIGNAL:%s\nHOTSPOT_SSID:%s\nHOTSPOT_ON:%s\nHOTSPOT_IP:%s\n' \
      "$host" "$ip" "$sig" "$hs_ssid" "$hs_on" "$hs_ip"
    ;;
  SCAN)
    out=$(nmcli -t -f SSID,SIGNAL,SECURITY device wifi list ifname "$IFACE" --rescan yes 2>/dev/null) || fail "unavailable"
    reply "OK"
    printf '%s\n' "$out"
    ;;
  SAVED)
    out=$(nmcli -t -f NAME,TYPE,ACTIVE,TIMESTAMP connection show 2>/dev/null) || fail "unavailable"
    reply "OK"
    while IFS= read -r line; do
      # NAME may contain escaped colons (\:); TYPE is the first unescaped field after the name.
      rest=${line#"${line%%:802-11-wireless:*}"}
      [[ "$rest" == :802-11-wireless:* ]] || continue
      name=${line%%:802-11-wireless:*}
      plain=${name//\\:/:}
      is_client_profile "$plain" || continue
      printf '%s:%s\n' "$name" "${rest#:802-11-wireless:}"
    done <<<"$out"
    ;;
  CONNECT)
    ssid=$arg1; pass=$arg2
    [[ -n "$ssid" && ${#ssid} -le 32 ]] || fail "invalid ssid"
    valid_text "$ssid" || fail "invalid ssid"
    [[ "$ssid" != -* ]] || fail "invalid ssid"
    if [[ -n "$pass" ]]; then
      [[ ${#pass} -ge 8 && ${#pass} -le 63 ]] || fail "invalid password"
      valid_text "$pass" || fail "invalid password"
    fi
    reply "OK"
    # Password goes through stdin, never argv. Output is discarded so nothing sensitive can leak.
    if [[ -n "$pass" ]]; then
      ( sleep 1; printf '%s\n' "$pass" | nmcli --ask device wifi connect "$ssid" ifname "$IFACE" ) </dev/null >/dev/null 2>&1 &
    else
      detach nmcli device wifi connect "$ssid" ifname "$IFACE"
    fi
    ;;
  UP)
    name=$arg1
    [[ -n "$name" && ${#name} -le 64 && "$name" != -* ]] || fail "invalid profile"
    valid_text "$name" || fail "invalid profile"
    is_client_profile "$name" || fail "unknown profile"
    reply "OK"
    detach nmcli connection up id "$name" ifname "$IFACE"
    ;;
  HOTSPOT)
    nmcli -t -f NAME connection show 2>/dev/null | grep -qx "$HOTSPOT_CON" || fail "no hotspot profile"
    case "$arg1" in
      on)  reply "OK"; detach nmcli connection up id "$HOTSPOT_CON" ifname "$IFACE" ;;
      off) reply "OK"; detach bash -c 'nmcli connection down id "$1"; nmcli device connect "$2"' _ "$HOTSPOT_CON" "$IFACE" ;;
      *)   fail "invalid argument" ;;
    esac
    ;;
  *)
    fail "unknown command"
    ;;
esac
