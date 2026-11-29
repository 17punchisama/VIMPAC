#!/usr/bin/env bash
# Validates infrastructure/docker-compose.yml with a generated DUMMY env file (no real token needed).
# The dummy file lives in a temp dir and is removed on exit. Usage: compose-config.sh [token-value]
# Passing an empty string simulates an empty token (must fail); omit the variable line with --unset.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
compose="$here/../infrastructure/docker-compose.yml"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
envf="$tmp/dummy.env"

if [ "${1-}" = "--unset" ]; then
  printf 'DEVICE_ID=dummy-device\n' > "$envf"
else
  printf 'DEVICE_ID=dummy-device\nCLOUDFLARED_TUNNEL_TOKEN=%s\n' "${1-dummy-not-a-real-token}" > "$envf"
fi

docker compose --env-file "$envf" -f "$compose" config -q
echo "compose-config: OK (validated with dummy env)"
