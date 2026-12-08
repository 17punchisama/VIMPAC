#!/usr/bin/env bash
# Fallback clock setting for a Pi with no RTC battery, on networks that block NTP (UDP 123).
# Run by vimpac-timesync.timer as root on the HOST. See docs/decisions/0012-http-time-fallback.md.
#
# 1. NTP already synchronised -> nothing to do.
# 2. Otherwise read the `Date` header of several well-known sites over plain HTTP (HTTPS cannot work while the
#    clock is wrong: certificates look "not yet valid", which is the problem being fixed).
# 3. Use the time only if at least MIN_AGREE sources agree within AGREE_S, it is after FLOOR_EPOCH, and it moves
#    the clock FORWARD by more than MIN_STEP_S. Never backwards: an on-path attacker could otherwise drag the clock
#    into the past and make expired certificates look valid again.
#
# Test hooks (scripts/test-timesync.sh): VIMPAC_TS_NOW (epoch), VIMPAC_TS_SYNCED (yes/no),
# VIMPAC_TS_DATES (one Date header value per line, instead of fetching), VIMPAC_TS_DRYRUN=1 (do not set the clock).
set -euo pipefail

SOURCES=(http://www.google.com http://www.cloudflare.com http://www.msftconnecttest.com/connecttest.txt http://detectportal.firefox.com/success.txt)
MIN_AGREE=2
AGREE_S=120
MIN_STEP_S=60
FLOOR_EPOCH=1735689600 # 2025-01-01, same rule as the recorder's CLOCK_PLAUSIBLE_AFTER

log() { printf 'vimpac-timesync: %s\n' "$*"; }

synced=${VIMPAC_TS_SYNCED:-$(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo no)}
if [ "$synced" = "yes" ]; then
  log "NTP is synchronised, nothing to do"
  exit 0
fi

fetch_dates() {
  if [ -n "${VIMPAC_TS_DATES+x}" ]; then
    printf '%s\n' "$VIMPAC_TS_DATES"
    return
  fi
  local url
  for url in "${SOURCES[@]}"; do
    # headers only, short timeout, no redirects followed, no cookies; only the Date line is kept
    curl -sI --max-time 5 --proto '=http' "$url" 2>/dev/null | tr -d '\r' | sed -n 's/^[Dd]ate: *//p' | head -n1 || true
  done
}

epochs=()
while IFS= read -r d; do
  [ -n "$d" ] || continue
  e=$(date -u -d "$d" +%s 2>/dev/null) || continue
  [ "$e" -ge "$FLOOR_EPOCH" ] && epochs+=("$e")
done < <(fetch_dates)

if [ "${#epochs[@]}" -lt "$MIN_AGREE" ]; then
  log "only ${#epochs[@]} usable time source(s) (need $MIN_AGREE): no internet yet? clock left as is"
  exit 0
fi

# median of the answers, then count how many agree with it
mapfile -t sorted < <(printf '%s\n' "${epochs[@]}" | sort -n)
median=${sorted[$(( ${#sorted[@]} / 2 ))]}
agree=0
for e in "${sorted[@]}"; do
  diff=$(( e > median ? e - median : median - e ))
  [ "$diff" -le "$AGREE_S" ] && agree=$((agree + 1))
done
if [ "$agree" -lt "$MIN_AGREE" ]; then
  log "time sources disagree ($agree of ${#sorted[@]} within ${AGREE_S}s): clock left as is"
  exit 0
fi

now=${VIMPAC_TS_NOW:-$(date -u +%s)}
step=$(( median - now ))
if [ "$step" -le "$MIN_STEP_S" ]; then
  if [ "$step" -lt "-$MIN_STEP_S" ]; then
    log "sources say the clock is ${step#-}s ahead: never moving backwards, clock left as is"
  else
    log "clock already within ${MIN_STEP_S}s"
  fi
  exit 0
fi

log "moving the clock forward by ${step}s to $(date -u -d "@$median" '+%Y-%m-%dT%H:%M:%SZ') ($agree sources agree)"
if [ "${VIMPAC_TS_DRYRUN:-0}" = "1" ]; then
  exit 0
fi
date -u -s "@$median" >/dev/null
# remember it, so the next boot without power starts from here and not from an older save
if command -v fake-hwclock >/dev/null; then fake-hwclock save >/dev/null 2>&1 || true; fi
