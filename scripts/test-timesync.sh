#!/usr/bin/env bash
# Tests for infrastructure/host/vimpac-timesync.sh. Uses its test hooks: no network, never sets the clock.
set -u
here=$(cd "$(dirname "$0")" && pwd)
script="$here/../infrastructure/host/vimpac-timesync.sh"
fails=0; total=0

NOW=$(date -u -d '2026-12-01T16:05:14Z' +%s) # the Pi woke up with last week's saved time
REAL='Tue, 08 Dec 2026 09:00:00 GMT'
REAL2='Tue, 08 Dec 2026 09:00:40 GMT'

# expect <name> <want text in output> [env assignments...]
expect() {
  local name=$1 want=$2; shift 2
  total=$((total+1))
  out=$(env VIMPAC_TS_DRYRUN=1 VIMPAC_TS_NOW="$NOW" VIMPAC_TS_SYNCED=no "$@" bash "$script" 2>&1); rc=$?
  if [ "$rc" -ne 0 ]; then echo "FAIL: $name (exit $rc): $out"; fails=$((fails+1)); return; fi
  case "$out" in *"$want"*) ;; *) echo "FAIL: $name: want '$want', got: $out"; fails=$((fails+1));; esac
}

expect "ntp synced: nothing to do" "nothing to do" VIMPAC_TS_SYNCED=yes VIMPAC_TS_DATES="$REAL"
expect "two agreeing sources move forward" "moving the clock forward" VIMPAC_TS_DATES="$REAL"$'\n'"$REAL2"
expect "goes to the agreed time" "2026-12-08T09:00:" VIMPAC_TS_DATES="$REAL"$'\n'"$REAL2"
expect "one source is not enough" "only 1 usable" VIMPAC_TS_DATES="$REAL"
expect "no internet" "only 0 usable" VIMPAC_TS_DATES=""
expect "garbage headers ignored" "only 1 usable" VIMPAC_TS_DATES="$REAL"$'\n''not a date'
expect "disagreeing sources rejected" "disagree" VIMPAC_TS_DATES="$REAL"$'\n''Wed, 30 Dec 2026 09:00:00 GMT'
expect "one liar outvoted" "moving the clock forward" VIMPAC_TS_DATES="$REAL"$'\n'"$REAL2"$'\n''Wed, 30 Dec 2030 09:00:00 GMT'
expect "never backwards" "never moving backwards" VIMPAC_TS_DATES='Mon, 01 Jan 2026 00:00:00 GMT'$'\n''Mon, 01 Jan 2026 00:00:30 GMT'
expect "before the floor ignored" "only 0 usable" VIMPAC_TS_DATES='Thu, 01 Jan 1970 00:00:00 GMT'$'\n''Thu, 01 Jan 1970 00:00:10 GMT'
expect "small difference left alone" "already within" VIMPAC_TS_NOW=$(date -u -d '2026-12-08T09:00:00Z' +%s) VIMPAC_TS_DATES="$REAL"$'\n'"$REAL2"

echo "test-timesync: $((total-fails))/$total passed"
[ "$fails" -eq 0 ]
