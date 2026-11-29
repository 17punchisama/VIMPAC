#!/usr/bin/env bash
# Temporary Cloudflare quick tunnel for the dashboard (random trycloudflare.com URL, no account, no token).
# Subcommands: up | url | down. Needs Docker Compose. Never creates users, never prints or stores secrets,
# never writes the URL to a file (it is read back from the cloudflared container log).
# Sourcing this file only defines functions (used by scripts/test-quick-tunnel.sh).
set -u

QT_URL_REGEX='^https://[a-z0-9-]+\.trycloudflare\.com$'
QT_PLACEHOLDER=unused-placeholder

# extract_url: reads cloudflared log text on stdin. Splits into tokens on whitespace and "|" (cloudflared prints
# the URL inside an ASCII box) and accepts a token only if the WHOLE token matches the strict regex (lowercase
# only, no userinfo, port, path or suffix). api.trycloudflare.com is cloudflare's own endpoint, not a tunnel.
# Prints the URL and returns 0 if exactly one distinct valid URL is found, else prints nothing and returns 1.
extract_url() {
  local found
  found=$(LC_ALL=C tr -s ' \t\r|' '\n' | LC_ALL=C grep -E "$QT_URL_REGEX" | LC_ALL=C grep -v -x 'https://api\.trycloudflare\.com' | LC_ALL=C sort -u)
  [ -n "$found" ] || return 1
  [ "$(printf '%s\n' "$found" | wc -l | tr -d ' ')" = "1" ] || return 1
  printf '%s\n' "$found"
}

# valid_url <string>: true if the string is exactly one acceptable quick tunnel URL.
valid_url() {
  case "$1" in *$'\n'*) return 1;; esac
  [ "$(printf '%s\n' "$1" | LC_ALL=C grep -cE "$QT_URL_REGEX")" = "1" ] && [ "$1" != "https://api.trycloudflare.com" ]
}

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
base="$here/../infrastructure/docker-compose.yml"
over="$here/../infrastructure/docker-compose.quick-tunnel.yml"

# Non-secret placeholder only to satisfy interpolation of the base file (see the override file header).
# VIMPAC_NO_SENSOR=1 (dev/demo only, no MPU6050) adds the override that removes the I2C device mapping.
nosensor="$here/../infrastructure/docker-compose.no-sensor.yml"
dc() {
  local files=(-f "$base" -f "$over")
  [ "${VIMPAC_NO_SENSOR:-}" = "1" ] && files+=(-f "$nosensor")
  CLOUDFLARED_TUNNEL_TOKEN="$QT_PLACEHOLDER" docker compose "${files[@]}" "$@"
}

current_url() { dc logs --no-log-prefix cloudflared-quick 2>/dev/null | extract_url; }

cmd_up() {
  local timeout=${QUICK_TUNNEL_TIMEOUT:-90} waited=0 url=""
  echo "This exposes the VIMPAC dashboard to the INTERNET at a random URL until you run: make quick-tunnel-down"
  echo "Reminder: a user must exist first: python -m app.manage create-user <name> (this script never creates users)."
  # App first with an empty origin list (fail closed), then the tunnel.
  VIMPAC_ALLOWED_ORIGINS="" dc up -d app || return 1
  VIMPAC_ALLOWED_ORIGINS="" dc up -d --no-deps cloudflared-quick || return 1
  echo "Waiting up to ${timeout}s for the tunnel URL..."
  while [ "$waited" -lt "$timeout" ]; do
    if url=$(current_url); then break; fi
    sleep 2; waited=$((waited+2))
  done
  if ! valid_url "$url"; then
    echo "quick-tunnel: no valid trycloudflare.com URL within ${timeout}s; stopping the tunnel." >&2
    cmd_down >/dev/null 2>&1
    return 1
  fi
  # Recreate only the app so it accepts state-changing requests from exactly this origin (ADR 0004).
  VIMPAC_ALLOWED_ORIGINS="$url" dc up -d --no-deps --force-recreate app || return 1
  echo
  echo "Dashboard URL: $url"
  echo "Log in with a user created beforehand, for example:"
  echo "  docker compose -f infrastructure/docker-compose.yml exec app python -m app.manage create-user <name>"
  echo "The URL is random, temporary and has no Cloudflare Access in front of it. Stop with: make quick-tunnel-down"
}

cmd_url() {
  local url
  if url=$(current_url) && valid_url "$url"; then echo "$url"; else echo "quick-tunnel: not running or no URL yet" >&2; return 1; fi
}

cmd_down() {
  dc stop cloudflared-quick
  dc rm -f cloudflared-quick
  # Recreate the app with no allowed origin (fail closed), removing the random origin.
  VIMPAC_ALLOWED_ORIGINS="" dc up -d --no-deps --force-recreate app
  echo "quick-tunnel: stopped, allowed origin cleared."
}

main() {
  command -v docker >/dev/null 2>&1 || { echo "quick-tunnel: docker not found" >&2; exit 1; }
  case "${1-}" in
    up) cmd_up ;;
    url) cmd_url ;;
    down) cmd_down ;;
    *) echo "usage: quick-tunnel.sh up|url|down" >&2; exit 2 ;;
  esac
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi
