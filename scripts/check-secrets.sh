#!/usr/bin/env bash
# Fails (exit 1) if tracked/untracked-but-not-ignored files look like they contain secrets.
# Scans the working tree only (not git history). Never prints more than the offending line fragment.
set -u

if ! root=$(git rev-parse --show-toplevel 2>/dev/null) || [ -z "$root" ]; then
  echo "check-secrets: FAILED: not inside a git repository (cannot list files)" >&2
  exit 1
fi
cd "$root" || exit 1
status=0

# NUL-delimited so filenames with spaces/newlines are handled. A git failure is an error, not a pass.
list=$(mktemp) || exit 1
trap 'rm -f "$list"' EXIT
if ! git ls-files -z --cached --others --exclude-standard > "$list"; then
  echo "check-secrets: FAILED: git ls-files failed" >&2
  exit 1
fi

# 1) real .env files must never be committed
tracked_env=$(git ls-files --cached | grep -E '(^|/)\.env($|\.)' | grep -v '\.env\.example$' || true)
if [ -n "$tracked_env" ]; then
  echo "FOUND: .env file is tracked"; status=1
fi

# 2) assignments of long literal values to secret-like names. The value is any run of >=16 characters that
#    are not whitespace or quotes, so passwords containing @ ! # $ % etc. are covered.
pat1='(token|password|passwd|secret|api[_-]?key|private[_-]?key)[A-Za-z_]*["'"'"']?[[:space:]]*[:=][[:space:]]*["'"'"']?[^[:space:]"'"'"']{16,}'
# 3) well-known key shapes
pat2='(-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[A-Za-z0-9_-]{30,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,})'
# 4) Cloudflare API tokens are 40 chars with no prefix: flag a 40-char token on a line that mentions cloudflare/cf_
pat3='(cloudflare|cf_)[^[:cntrl:]]*[^A-Za-z0-9_-][A-Za-z0-9_-]{40}([^A-Za-z0-9_-]|$)'
# Placeholders are judged on the MATCHED fragment only, so a trailing comment such as "# example" cannot
# hide a real value. Function calls (token = client.get_token(x)) and ${VAR} references are not secrets.
ignore='(CHANGE_ME|placeholder|example|<[^>]+>|\$\{|[:=][[:space:]]*["'"'"']?[A-Za-z_][A-Za-z0-9_.]*\()'

while IFS= read -r -d '' f; do
  # docs/reviews/ is scanned on purpose: reports must describe secrets, never quote them.
  case "$f" in scripts/check-secrets.sh|.env.example) continue ;; esac
  # Third-party and generated web files (npm install / vite build output). Narrow on purpose: only these two
  # locations are skipped, every other directory (including other dist/ folders) is still scanned.
  case "$f" in apps/web/node_modules/*|apps/web/dist/*) continue ;; esac
  [ -f "$f" ] || continue
  hits=$(grep -InEio -- "$pat1" "$f" | grep -vEi -- "$ignore")
  if [ -n "$hits" ]; then
    # Print only file:line, never the matched value, so a real secret does not land in logs.
    printf '%s\n' "$hits" | cut -d: -f1 | sed "s#^#$f:#"
    echo "  ^ possible secret in $f"; status=1
  fi
  if grep -InE -- "$pat2" "$f" >/dev/null; then
    grep -InE -- "$pat2" "$f" | cut -d: -f1 | sed "s#^#$f:#"; echo "  ^ secret-shaped string in $f"; status=1
  fi
  if grep -InEi -- "$pat3" "$f" >/dev/null; then
    echo "$f: possible Cloudflare API token (40 chars)"; status=1
  fi
done < "$list"

[ $status -eq 0 ] && echo "check-secrets: OK"
exit $status
