#!/usr/bin/env bash
# Tests URL parsing/validation of scripts/quick-tunnel.sh. No network, no docker needed.
set -u
here=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=quick-tunnel.sh
. "$here/quick-tunnel.sh"
fails=0

# want_url <name> <log text> <expected url or empty for reject>
want_url() {
  got=$(printf '%s\n' "$2" | extract_url); rc=$?
  if [ -n "$3" ]; then
    { [ "$rc" -eq 0 ] && [ "$got" = "$3" ]; } || { echo "FAIL: $1 (rc=$rc got='$got')"; fails=$((fails+1)); }
  else
    { [ "$rc" -ne 0 ] && [ -z "$got" ]; } || { echo "FAIL: $1 should be rejected (got='$got')"; fails=$((fails+1)); }
  fi
}

ok='https://quiet-green-fox-42.trycloudflare.com'
want_url "boxed cloudflared line" "2026-11-28T10:00:00Z INF |  $ok  |" "$ok"
want_url "bare url line" "$ok" "$ok"
want_url "crlf line" "$(printf 'INF |  %s  |\r' "$ok")" "$ok"
want_url "same url twice" "$(printf '%s\n%s' "$ok" "$ok")" "$ok"
want_url "no url" "INF Requesting new quick Tunnel on trycloudflare.com..." ""
want_url "empty input" "" ""
want_url "api endpoint only" 'ERR failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel"' ""
want_url "bare api host" "https://api.trycloudflare.com" ""
want_url "other domain" "https://quiet-fox.evil.com" ""
want_url "suffix domain" "https://quiet-fox.trycloudflare.com.evil.com" ""
want_url "prefix domain" "https://evil.com/https://x.trycloudflare.com" ""
want_url "userinfo trick" "https://x.trycloudflare.com@evil.com" ""
want_url "userinfo before" "https://evil.com@x.trycloudflare.com" ""
want_url "uppercase host" "https://QUIET-FOX.trycloudflare.com" ""
want_url "uppercase domain" "https://quiet-fox.TryCloudflare.com" ""
want_url "uppercase scheme" "HTTPS://quiet-fox.trycloudflare.com" ""
want_url "http scheme" "http://quiet-fox.trycloudflare.com" ""
want_url "path appended" "https://quiet-fox.trycloudflare.com/admin" ""
want_url "port appended" "https://quiet-fox.trycloudflare.com:8443" ""
want_url "trailing text glued" "https://quiet-fox.trycloudflare.com,evil" ""
want_url "quoted url" "\"$ok\"" ""
want_url "nested subdomain" "https://a.b.trycloudflare.com" ""
want_url "empty label" "https://.trycloudflare.com" ""
want_url "underscore label" "https://a_b.trycloudflare.com" ""
want_url "two different urls (ambiguous)" "$(printf '%s\n%s' "$ok" 'https://other-name.trycloudflare.com')" ""
want_url "shell metachar" 'https://x.trycloudflare.com;rm' ""
want_url "unicode lookalike" "https://quiet-fоx.trycloudflare.com" ""

# valid_url: strict, single value
valid_url "$ok" || { echo "FAIL: valid_url rejected good url"; fails=$((fails+1)); }
for bad in "" "$ok/" " $ok" "$ok evil" "https://api.trycloudflare.com" "https://EVIL.trycloudflare.com" "$(printf '%s\nhttps://evil.com' "$ok")"; do
  if valid_url "$bad"; then echo "FAIL: valid_url accepted '$bad'"; fails=$((fails+1)); fi
done

if [ "$fails" -eq 0 ]; then echo "test-quick-tunnel: all passed"; else echo "test-quick-tunnel: $fails failure(s)"; exit 1; fi
