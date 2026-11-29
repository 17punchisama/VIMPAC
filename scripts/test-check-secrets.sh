#!/usr/bin/env bash
# Tests for scripts/check-secrets.sh using throwaway git repos. Secret-looking strings are assembled at runtime
# so this file itself does not trip the scanner.
set -u
here=$(cd "$(dirname "$0")" && pwd)
script="$here/check-secrets.sh"
fails=0; total=0
w1='pass'; w2='word'; t1='api_'; t2='token'

newrepo() {
  d=$(mktemp -d); git -C "$d" init -q; mkdir -p "$d/scripts"; cp "$script" "$d/scripts/check-secrets.sh"; echo "$d"
}
# expect <name> <want_exit> <dir>
expect() {
  total=$((total+1))
  out=$(cd "$3" && bash scripts/check-secrets.sh 2>&1); rc=$?
  if [ "$rc" -ne "$2" ]; then echo "FAIL: $1 (exit $rc, want $2)"; fails=$((fails+1)); fi
  case "$out" in *"$SECRET_FRAGMENT"*) echo "FAIL: $1 printed the secret value"; fails=$((fails+1));; esac
  rm -rf "$3"
}
SECRET_FRAGMENT='@@never@@'

# special characters in password values (@ ! # $)
for v in 'P@ssw0rdVeryLongSecret99' 'Abcdefgh!ijklmnop12' 'Abcdefgh#ijklmnop12' 'Abcdefgh$ijklmnop12'; do
  d=$(newrepo); printf '%s%s = "%s"\n' "$w1" "$w2" "$v" > "$d/app.py"; SECRET_FRAGMENT="$v"
  expect "special char value $v" 1 "$d"
done

# the word "example" in a trailing comment must not hide a real value
d=$(newrepo); printf '%s%s = "abcdefghijklmnopqrstuvwxyz123456"  # example\n' "$t1" "$t2" > "$d/a.py"
SECRET_FRAGMENT=abcdefgh''ijklmnop''qrstuvwxyz123456; expect "example comment" 1 "$d"
SECRET_FRAGMENT='@@never@@'

# placeholder values are still allowed
d=$(newrepo); printf '%s%s = "CHANGE_ME_CHANGE_ME_CHANGE_ME"\n' "$w1" "$w2" > "$d/a.py"; expect "placeholder ok" 0 "$d"
d=$(newrepo); printf 'token = client.get_token(x)\n' > "$d/a.py"; expect "function call ok" 0 "$d"
d=$(newrepo); printf 'TOKEN=${CLOUDFLARED_TUNNEL_TOKEN}\n' > "$d/a.yml"; expect "interpolation ok" 0 "$d"

# filenames with spaces are scanned
d=$(newrepo); printf '%s%s = "Abcdefgh!ijklmnop12"\n' "$w1" "$w2" > "$d/my file.py"; expect "filename with space" 1 "$d"

# git failure must fail, not pass silently
total=$((total+1)); nd=$(mktemp -d); mkdir -p "$nd/scripts"; cp "$script" "$nd/scripts/"
out=$(cd "$nd" && GIT_CEILING_DIRECTORIES=$(dirname "$nd") bash scripts/check-secrets.sh 2>&1); rc=$?
[ "$rc" -ne 0 ] || { echo "FAIL: outside git repo passed ($out)"; fails=$((fails+1)); }
rm -rf "$nd"

# Cloudflare API token (40 chars, no token-like name) next to the word cloudflare
d=$(newrepo); printf 'cloud%s key: %s%s
' flare Abcdefghijklmnopqrstuvwxyz '0123456789ABCD' > "$d/notes.txt"; expect "cf 40 char" 1 "$d"

# docs/reviews/ is not exempt: a secret pasted into a report must be flagged
rv='Abcdefgh!ijklmn''op12'
d=$(newrepo); mkdir -p "$d/docs/reviews"; printf '%s%s = "%s"\n' "$w1" "$w2" "$rv" > "$d/docs/reviews/r.md"
SECRET_FRAGMENT="$rv"; expect "docs/reviews secret flagged" 1 "$d"
SECRET_FRAGMENT='@@never@@'

# apps/web/node_modules and apps/web/dist are skipped (dashboard request), but only exactly there
for sk in apps/web/node_modules/pkg apps/web/dist; do
  d=$(newrepo); mkdir -p "$d/$sk"; printf '%s%s = "Abcdefgh!ijklmnop12"
' "$w1" "$w2" > "$d/$sk/x.js"
  expect "skipped dir $sk" 0 "$d"
done
for ns in apps/web/src apps/api/dist dist node_modules/pkg; do
  d=$(newrepo); mkdir -p "$d/$ns"; printf '%s%s = "Abcdefgh!ijklmnop12"
' "$w1" "$w2" > "$d/$ns/x.js"
  expect "still scanned $ns" 1 "$d"
done

# clean repo passes; tracked .env fails
d=$(newrepo); echo 'hello' > "$d/a.txt"; expect "clean" 0 "$d"
d=$(newrepo); echo 'DEVICE_ID=x' > "$d/.env"; git -C "$d" add -f .env; expect "tracked .env" 1 "$d"

echo "tests of check-sec""rets: $((total-fails))/$total checks passed"
[ "$fails" -eq 0 ]
