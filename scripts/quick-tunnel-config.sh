#!/usr/bin/env bash
# Validates the quick tunnel compose flow and that it does not weaken the named tunnel guard.
# Dummy values only, no network, no containers started.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
base="$here/../infrastructure/docker-compose.yml"
over="$here/../infrastructure/docker-compose.quick-tunnel.yml"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
empty="$tmp/empty.env"; : > "$empty"
fail() { echo "quick-tunnel-config: $1" >&2; exit 1; }

# 1. quick flow validates with only the non-secret placeholder (no real token anywhere).
out=$(CLOUDFLARED_TUNNEL_TOKEN=placeholder docker compose --env-file "$empty" -f "$base" -f "$over" config)
# 2. quick service has the expected origin; named service sits behind a profile.
printf '%s\n' "$out" | grep -q 'http://app:8000' || fail "origin http://app:8000 missing"
svc=$(CLOUDFLARED_TUNNEL_TOKEN=placeholder docker compose --env-file "$empty" -f "$base" -f "$over" config --services | sort | tr '\n' ' ')
[ "$svc" = "app cloudflared-quick " ] || fail "unexpected active services: $svc"
# 3. guard intact: base file alone must still FAIL without a token.
if docker compose --env-file "$empty" -f "$base" config -q 2>/dev/null; then
  fail "base file accepted a missing token (guard weakened)"
fi
# 4. allowed origin defaults to empty (fail closed) and is passed through when set.
printf '%s\n' "$out" | grep -q 'VIMPAC_ALLOWED_ORIGINS: ""' || fail "allowed origin default is not empty"
o2=$(VIMPAC_ALLOWED_ORIGINS=https://abc-def.trycloudflare.com CLOUDFLARED_TUNNEL_TOKEN=placeholder \
  docker compose --env-file "$empty" -f "$base" -f "$over" config)
printf '%s\n' "$o2" | grep -q 'VIMPAC_ALLOWED_ORIGINS: https://abc-def.trycloudflare.com' || fail "allowed origin not passed through"
echo "quick-tunnel-config: OK (dummy values, no network)"
