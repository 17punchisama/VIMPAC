# Review: whole repo, focus on infra commit 50f4e35 (2026-11-27)

Reviewer: independent, read-only. Ran: `python -m unittest discover -s tools -p "test_*.py"` (6 tests OK) and `bash scripts/check-secrets.sh` (OK).
`make` not installed, so Makefile targets were read, not run. No .env file read, no network call, no git state change.
Evidence level: static reading only. Nothing here was run on a Pi, with systemd, NetworkManager, Docker or the Cloudflare API.

## HIGH
None found. (No secret in repo, no privileged/docker-socket/"/" mount, password never in argv/log/output in the handler, no free shell.)

## MEDIUM

### M1. cloudflared TUNNEL_TOKEN is probably empty at runtime (compose interpolation vs env_file)
- infrastructure/docker-compose.yml:47-49 uses `${CLOUDFLARED_TUNNEL_TOKEN}`; `env_file: ../.env` (line 9) only feeds the `app` container. Compose `${}` interpolation reads `infrastructure/.env` (project dir) or the shell, not `../.env`.
- Effect: tunnel container starts with a blank token (warning only) and fails; fails closed, but the documented flow does not work. Makefile `compose-config` (Makefile:19-23) only checks syntax and would not catch it.
- Reproduce: on a machine with Docker, put a dummy value only in repo-root .env, run `docker compose -f infrastructure/docker-compose.yml config` and see the variable is unset. Fix: `env_file: ../.env` on cloudflared (and name the var TUNNEL_TOKEN) or `--env-file ../.env`.

### M2. Socket directory ownership may block uid/gid 10001 (unverified)
- infrastructure/host/vimpac-wifi.socket:10-14: `DirectoryMode=0750`, `SocketGroup=vimpac`. As I understand systemd, the parent dir /run/vimpac is created root:root with that mode, and SocketGroup applies only to the socket node. The container user (gid 10001) would then lack `x` on the directory and could not reach the socket. If Docker creates /run/vimpac first (bind mount) it is 0755 root and works by accident, order-dependent.
- Verify on the Pi: `ls -ld /run/vimpac; sudo -u '#1' ...` / run as uid 10001 `socat - UNIX-CONNECT:/run/vimpac/wifi.sock`. Fix: `systemd-tmpfiles` rule or `RuntimeDirectory`-style creation with `root:vimpac 0750`.
- Also compose has no `group_add` for the i2c group yet (docker-compose.yml:24-27, known TBD), so I2C access would also fail.

### M3. infrastructure/host/README.md install steps are incomplete
- README line `install -m 0755 vimpac-wifi-handler.sh /usr/local/lib/vimpac/...` fails if the directory does not exist (`install` without `-d`/`-D` does not create parents). Reproduce on any Linux box in an empty /usr/local/lib.

### M4. nmcli `--ask` with piped stdin is unverified
- infrastructure/host/vimpac-wifi-handler.sh:45. Whether nmcli reads the password from a non-tty stdin in `--ask` mode is not established (file header admits it). If it does not, CONNECT always returns "connect failed". Only a Pi test can settle it. Test coverage for the handler is zero (no shell tests, no mock nmcli).
- Hardening review: `RestrictAddressFamilies=AF_UNIX`, `ProtectSystem=strict`, `PrivateTmp`, `PrivateDevices` should NOT break nmcli, because it talks to NetworkManager over the system D-Bus unix socket and NM (a separate daemon) writes the connection files. Looks correct. The service still runs as root with a full capability set (service:5-22): consider `CapabilityBoundingSet=` and `RuntimeMaxSec=` (see L2).

### M5. Published port and unpinned images
- docker-compose.yml:13-16 publishes `8000:8000` on all interfaces (plain HTTP over Wi-Fi LAN) while auth cookie flags are an undecided item (ADR 0004). Flagged TBD(user) already; still a real exposure before CSRF/cookie is decided. Bind to 127.0.0.1 unless LAN is wanted.
- docker-compose.yml:45 `cloudflared:latest` and Dockerfile base tag not digest-pinned (acknowledged TBD). CLAUDE rule/infra-devops.md says "pin version".

### M6. check-secrets false negatives
- scripts/check-secrets.sh:15,22. Reproduced:
  - A password assignment whose quoted value is 16+ characters and contains `@` is NOT flagged (value class stops at `@`, so fewer than 16 chars match; same for `!`, `#`, `$`).
  - Any line containing the word `example`/`placeholder` is dropped whole: a token assignment with a 32-character value followed by a trailing `# example` comment passes.
  - Line 4/7: if `git` fails the script falls back to `pwd`, `files` is empty and it prints "check-secrets: OK" (silent pass).
  - Line 19 `for f in $files` splits on spaces in filenames. Only the working tree is scanned, not history.
  - Cloudflare API tokens (40 chars, no prefix) without a `token`-like variable name are not detected.
- Reproduce with the two `printf | grep` lines shown above against the same patterns.

### M7. Claude permission denies are narrow
- .claude/settings.json: `Read(./.env)` / `Read(./.env.*)` only cover repo-root files via the Read tool. `provisioned/.env` (written by the provisioning tool and containing the tunnel token) and any nested .env are not covered; Bash `cat`, Grep and Glob are not covered. `Bash(rm -rf:*)` is bypassed by `rm -fr` / `rm -r -f`. `Read(./.env.*)` also blocks `.env.example`. Suggest `Read(**/.env)`, `Read(**/.env.*)` and Bash cat/type patterns.

### M8. Provisioning tool: tests are mock-only, HTTP layer never exercised
- tools/test_provision_device.py: only FakeClient. `HttpCloudflareClient` (tools/provision-device.py:69-116) request building, error handling and the endpoints are untested (docstring admits it). No test asserts `.env` file mode 0600 or Windows behavior. `test_token_not_printed` covers `provision()`, not `main()` output path. This is evidence of logic only, not of Cloudflare correctness.
- Windows: `os.chmod(tmp, 0o600)` (provision-device.py:147) only toggles the read-only flag; it does not restrict ACLs. The file inherits the parent directory ACL, so "mode 0600" is not true on Windows (developer machine here is Windows). Document it or warn.

## LOW
- L1. Handler input: `IFS=$'\t'` treats tab as whitespace IFS, so `CONNECT<TAB><TAB>pw` collapses fields (ssid=pw, pass empty); rejected by length check, no security impact (handler.sh:18). 64-hex WPA PSKs are rejected by the 63 limit (:42). `read -t 10` has no `-n` size cap (:18).
- L2. No `RuntimeMaxSec`/nmcli `--wait` bound on a hung connect; `TimeoutStartSec` on a Type=simple unit does not bound runtime (service:11).
- L3. Wi-Fi handler: the contract in contracts/openapi.yaml still treats wifi as stretch, and the handler's SCAN/STATUS output formats (nmcli -t, `:`-escaped) are not yet specified for backend-api.
- L4. Provisioning: `update_env_file` does not handle `export KEY=` lines or token values with newlines; registry write is not atomic (provision-device.py:154-160); a corrupt registry raises a traceback after the .env was already written; CNAME upsert ignores an existing A/AAAA record of the same name; urllib forwards the Authorization header on redirects (fixed https base, low).
- L5. Dockerfile: correct (multi-stage, non-root 10001, healthcheck exits non-zero on HTTP errors, venv python resolves because both stages use the same base). `CMD python -m app.main` references a module that does not exist (apps/api/app has only `__init__.py` dirs), so the container restart-loops under `restart: unless-stopped` until backend-api adds it (documented TBD at Dockerfile:35). `requirements.txt` is empty so `pip install` is a no-op.
- L6. .gitignore: `data/` matches any directory named `data` at any depth and could hide future fixtures; no ignore for `*.pem`, `*.key`, cloudflared credentials JSON. `provisioned/.env`, `.env.tmp*` and `__pycache__` are correctly ignored (verified with git check-ignore); tools/__pycache__ exists on disk but is untracked.
- L7. CRLF/LF: .gitattributes forces LF for *.sh and Makefile; `git ls-files --eol` shows all infra scripts i/lf w/lf. No risk found. The handler tolerates trailing CR on cmd/pass but not on ssid in the middle field (not an issue with LF clients).
- L8. Scope: commit 50f4e35 (single author, so agent attribution is not recoverable from git) touched `apps/api/.dockerignore` (backend-api territory by CLAUDE.md, but it is the Dockerfile's companion; benign) and `docs/hardware-checklist.md` (permitted by CLAUDE.md). No other out-of-scope edits seen in `git log --stat`. Contracts commits touched only contracts/ and docs/.
- L9. enable-i2c.sh: `set -e` with `ls -l /dev/i2c-*` guarded by `||`; fine. `raspi-config nonint do_i2c 0` semantics (0 = enable) are as I recall them; UNTESTED.

## Contracts re-check against docs/reviews/2026-11-27-contracts-consistency.md
- Closed since that review: H2 (capture_sessions with UNIQUE(session_id, window_index), db-schema.sql:54-78), M1/M2 (offline vs no_data; DeviceStatus.state now includes null/no_data, openapi.yaml:570), M3 (features.md:27-28 states rms/peak before Hann, spectrum after Hann; still marked "proposal, awaiting confirmation"), M5 (dominant_frequency naming now matches, openapi.yaml:524), M8 (409 on deleting last user, openapi.yaml:88-93), M9 (409 on sensor config during baseline, :211-219).
- Known/pending, not re-reported: CSRF/cookie (ADR 0004: `grep -i csrf|samesite|httponly contracts/openapi.yaml` still returns nothing), manifest schema gaps.
- Still open (spot-checked, lower confidence): only 16 `required:` lists in openapi.yaml (nullability/required fields mostly unstated); features.md:30 spectrum scaling still TBD; kurtosis definition TBD. Did not re-verify M6, M7, M10, L2-L9 line by line.

## What was checked and found OK
- Secrets: working tree scanned by check-secrets (OK); provisioning tool never prints/stores the API token, writes only DEVICE_ID and CLOUDFLARED_TUNNEL_TOKEN, registry has no secret, dry-run default makes no network call and does not read credentials; error messages omit headers/bodies; `.env` write is atomic via mkstemp + os.replace (mkstemp is 0600 on POSIX).
- Compose: no privileged, no docker socket, no "/" mount (only /run/vimpac dir and a named volume), cap_drop ALL, no-new-privileges, read_only app with tmpfs /tmp, origin for tunnel is app:8000 only.
- Handler: fixed command allowlist, no eval/`set -x`, ssid/password length and control-character validation, ssid starting with `-` rejected, password via stdin only, command output discarded, StandardError to journal carries nothing sensitive.
- Tests run: 6/6 pass (mock only; no hardware or Cloudflare evidence).
