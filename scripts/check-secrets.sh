#!/usr/bin/env bash
# Fails (exit 1) if tracked/untracked-but-not-ignored files look like they contain secrets.
set -u
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
status=0

files=$(git ls-files --cached --others --exclude-standard 2>/dev/null | grep -v -e '^scripts/check-secrets.sh$' -e '^\.env\.example$')

# 1) real .env files must never be committed
if git ls-files --cached | grep -E '(^|/)\.env($|\.)' | grep -v '\.env\.example$' | grep -q .; then
  echo "FOUND: .env file is tracked"; status=1
fi

# 2) assignments of long literal values to secret-like names
pat1='(token|password|passwd|secret|api[_-]?key|private[_-]?key)[A-Za-z_]*["'"'"']?[[:space:]]*[:=][[:space:]]*["'"'"']?[A-Za-z0-9_./+=-]{16,}'
# 3) well-known key shapes
pat2='(-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[A-Za-z0-9_-]{30,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,})'

for f in $files; do
  [ -f "$f" ] || continue
  # Skips placeholders and values that are function calls (e.g. token = client.get_token(x)).
  if grep -InEi "$pat1" "$f" | grep -vEi '(CHANGE_ME|placeholder|example|\$\{|[:=][[:space:]]*[A-Za-z_][A-Za-z0-9_.]*\()' ; then
    echo "  ^ possible secret in $f"; status=1
  fi
  if grep -InE "$pat2" "$f"; then
    echo "  ^ secret-shaped string in $f"; status=1
  fi
done

[ $status -eq 0 ] && echo "check-secrets: OK"
exit $status
