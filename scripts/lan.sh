#!/usr/bin/env bash
# LAN / hotspot mode for the Pi (no domain, no tunnel). Subcommands: up | down | logs | status | create-user <name> [--role r] | manage <cmd> ... | config
# Never prints secrets. `up` builds the image on the machine it runs on (several minutes on a Pi the first time).
set -eu
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root="$here/.."
base="$root/infrastructure/docker-compose.yml"
lan="$root/infrastructure/docker-compose.lan.yml"
nosensor="$root/infrastructure/docker-compose.no-sensor.yml"
hs="$root/infrastructure/docker-compose.hs.yml"

dc() {
  local files=(-f "$base" -f "$lan") envopt=()
  # Calibration only: map the ADS1115 that reads the HS reference sensor (docs/hs-reference-setup.md)
  if [ "${VIMPAC_HS_REFERENCE:-}" = "1" ] || grep -qs '^VIMPAC_HS_REFERENCE=1' "$root/.env"; then files+=(-f "$hs"); fi
  if [ "${VIMPAC_NO_SENSOR:-}" = "1" ]; then files+=(-f "$nosensor"); export VIMPAC_REAL_SENSOR=false; fi
  [ -f "$root/.env" ] && envopt=(--env-file "$root/.env")
  # Non-secret placeholder only to satisfy the ":?" guard of the base file (the named cloudflared is in a profile).
  CLOUDFLARED_TUNNEL_TOKEN=unused-placeholder docker compose ${envopt[@]+"${envopt[@]}"} "${files[@]}" "$@"
}

case "${1:-}" in
  up)          dc up -d --build app ;;   # restart: unless-stopped brings it back after every power-up
  down)        dc stop app ;;            # stops the app, keeps the data volume
  logs)        dc logs -f --tail=100 app ;;
  status)      dc ps app ;;
  restart)     dc restart app ;;         # e.g. after copying new models into ml/models
  create-user) shift; dc exec app python -m app.manage create-user "$@" ;;
  manage)      shift; dc exec app python -m app.manage "$@" ;;   # unlock | revoke-sessions | set-password | set-role
  config)      dc config -q && echo "lan compose config OK" ;;
  *)           echo "usage: $0 up|down|logs|status|restart|create-user <name> [--role r]|manage <cmd> ...|config" >&2; exit 2 ;;
esac
