# Review: branch feat/infra-review-fixes (2026-11-28)

Scope: commits 424868a (M1/M2/M5), 23f8e1f (M3), ae61c5b (M6), f2db52e (M7), against docs/reviews/2026-11-27-repo-review-infra.md.

## Verdict
No HIGH finding. 3 MEDIUM, 4 LOW. Each claimed fix resolves its finding in substance. The MEDIUM items are residual gaps and one scope issue.

## What I ran vs only read
Ran (output seen):
- `bash scripts/test-check-secrets.sh`: 13/13 checks passed.
- `bash scripts/check-secrets.sh`: `check-secrets: OK`.
- `python -m unittest discover -s tools -p "test_*.py"`: 6 tests, OK.
- `docker compose --env-file <dummy file in scratchpad, outside repo> -f infrastructure/docker-compose.yml config -q` with three dummy envs, then deleted:
  - Token set: still exit 1, because `app` has `env_file: ../.env` and no `.env` exists in this checkout. This is not a defect in the fix. A full positive compose validation needs a (gitignored) `.env`, which I did not create.
  - Token missing, and token empty: both exit 1 with the `:?` message "required variable CLOUDFLARED_TUNNEL_TOKEN is missing a value". This confirms the `:?` guard works for unset and empty values.
- I did not run `make test` as a whole. Its two parts were run separately (above); the target only adds the `bash scripts/test-check-secrets.sh` line to the unittest run.

Only read, not run:
- tmpfiles rule, host README steps, systemd units (no Pi, no systemd here).
- The deny rules (I cannot test them against the Claude Code matcher).
- The claims about the cloudflared image manifest and the buildx arm64 build.

## Per-finding assessment
- M1 (tunnel token interpolation): fixed. `${VAR:?}` aborts on unset or empty. Makefile `compose-config` now uses the real `.env` via `--env-file` and fails if the file is missing. The error text names the variable only and does not echo values. Caveat: any other direct `docker compose up` without `--env-file .env` (e.g. a systemd unit or README step) will fail loudly. That is acceptable but should be documented wherever the Pi start command is defined (see LOW-1).
- M2 (port exposure): fixed. `127.0.0.1:8000:8000` is correct. provision-device.py sets the origin to `http://app:8000`, which uses the compose network, so the tunnel does not depend on the host port.
- M5 (cloudflared `:latest`): fixed with a pinned tag. This is a tag, not a digest, and is already noted as TBD.
- M3 (/run/vimpac): `d /run/vimpac 0750 root vimpac -` is correct, and the `install -D` fix is correct. The group must exist before tmpfiles runs, and the README orders `groupadd` first. The socket unit's `DirectoryMode=0750` is harmless once the directory exists. Unverified on hardware (listed in the checklist).
- M6 (check-secrets): the known false negatives are now covered. Special characters in values, a trailing "example" comment, filenames with spaces, a git failure that must not pass, and a 40-char Cloudflare-style token are all tested. Matched values are not printed (only file:line), and a test asserts this.
- M7 (deny rules): partly resolved, see MEDIUM-2 and LOW-3.

## MEDIUM

### MEDIUM-1: scope violation, `.claude/settings.json` changed on the infra branch
`.claude/settings.json` is not in an infra-devops folder (infrastructure/, scripts/, tools/, apps/api/Dockerfile, Makefile). CLAUDE.md also lists "แก้สิ่งที่มีผลต่อความปลอดภัย" under "must ask the user first". The commit is f2db52e. I could not determine from the repo whether the user approved it. Reproduce: `git diff main..feat/infra-review-fixes --stat`. Action: the user should confirm this change explicitly or move it to a separate, user-approved commit. Similarly, `docs/hardware-checklist.md` is a shared doc (acceptable, since it is the designated place for unverified items), and `docs/reviews/2026-11-27-repo-review-infra.md` is the reviewer's file, committed in 95161ed on this branch (benign).

### MEDIUM-2: deny rules are narrower for some `.env.*` variants and block `.env.example`
- The old `Read(./.env.*)` was replaced by an enumerated list (`.env`, `.env.local`, `.env.production`, `.env.development`, `.env.tmp*`). Files such as `.env.staging`, `.env.backup` or `.env.prod` are no longer denied for Read. This is a regression in coverage. The `.gitignore` pattern `.env.*` does cover them for git, but not for the agent. Suggest `Read(**/.env.*)` plus an explicit allow for `.env.example`.
- The Bash patterns `cat *.env*`, `cat **/.env*`, `type *.env*` match `cat .env.example` too, so agents are blocked from reading the legitimate placeholder file with those commands (they can use Read). Minor friction, not a security problem.
- Bash deny patterns are best-effort only. `head`, `tail`, `sed`, `less`, `python -c`, `Get-Content`, `cat < .env`, or `cd x && cat .env` are not covered. These are defense in depth and must not be described as a guarantee that secrets are unreachable.

### MEDIUM-3: check-secrets skips `docs/reviews/` entirely
`scripts/check-secrets.sh` `case ... docs/reviews/*) continue`. A real secret pasted into a review report (e.g. by an agent quoting a finding) would never be detected, and this very directory is where reports quoting secret-like strings are likely. The test script does not cover this skip. Suggested fix: scan docs/reviews/ but keep a small allowlist of fake patterns, or require reports to use descriptions, as this review does. Reproduce: put a fake long `password = "..."` line in docs/reviews/x.md in a throwaway repo and run the script; it exits 0. (I verified by reading the case statement, not by running that repro.)

## LOW
- LOW-1: `Makefile` `compose-config` requires a real `.env` and fails on a fresh checkout or in CI. That is intended, but `make` has no `.env`-free validation path now. CI, if added, will need a dummy `.env`. Document it.
- LOW-2: `ignore` placeholder regex tests the matched fragment for the word "example"/"placeholder". A real secret that happens to contain "example" (or ends with `(`-like call syntax) is skipped. Also pat3 (40-char token near the word "cloudflare") can flag 40-char git SHAs on such lines. Both are small.
- LOW-3: unverified claims in `docs/hardware-checklist.md`: "ตรวจ manifest แล้ว" for `cloudflare/cloudflared:2026.11.2` and "สำเร็จ 2026-11-28" for the buildx arm64 build. I could not verify either from the repo (no logs or output saved). Both rows are correctly left unchecked, so this is low risk, but evidence should be attached or the wording softened.
- LOW-4: the `make test` target now runs `bash scripts/test-check-secrets.sh`. On Windows without bash this breaks `make test`. It also prints a CRLF warning from a throwaway repo (cosmetic). The test script writes secret-shaped strings only at runtime and cleans up its temp dirs; I saw no leftover issue.

## Security rules in CLAUDE.md
Checked in the diff: no `privileged`, no docker socket or `/` mount, no Cloudflare API token on the Pi (only the tunnel token variable, referenced as `${...}`), no secret literal in the diff, check-secrets does not print matched values, and the Wi-Fi socket is a directory mount only. The port is now loopback only, which reduces exposure. No new findings against these rules.

## Not covered
No Pi or systemd runtime tests, no real Cloudflare tunnel test, and no test of the Claude Code deny-rule matcher.
