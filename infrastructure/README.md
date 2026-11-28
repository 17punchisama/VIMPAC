# infrastructure

Compose stack for one Pi (`docker-compose.yml`) and host-side scripts (`host/`). Owner: infra-devops.
Validate without a device: `bash scripts/compose-config.sh`.

## Image build (API + dashboard)
- The build context is the REPO ROOT because the image also builds `apps/web` (stage `web`, Node only there, no
  Node in the runtime image). The static files end up in `/app/web` and `VIMPAC_WEB_DIR=/app/web` is set.
- Build: `docker buildx build --platform linux/arm64 -f apps/api/Dockerfile -t vimpac-api:local .`
  (or `make build-arm64`; compose does the same through `build.context: ..`).
- The root `.dockerignore` is an allowlist (`*` first, then only `apps/api/app`, `apps/api/requirements.txt` and
  the `apps/web` sources). `.env`, `.git`, `.claude`, `tools/`, `docs/`, tests, `node_modules` and `dist` are never
  sent to the builder. Add a path there only on purpose. Runtime deps come from `requirements.txt` only.

## Compose network and trusted proxies
- The `vimpac` network has a pinned subnet `10.89.77.0/24`. `app` and `cloudflared` are attached to it.
- `app` receives `VIMPAC_TRUSTED_PROXIES=10.89.77.0/24` inline (not a secret, works without `.env`).
  The API trusts `CF-Connecting-IP` for rate limiting only when the TCP peer is inside that list.
- The two values must be changed together. If the subnet clashes with a network the Pi joins over Wi-Fi,
  pick another private /24 and update both places.
- SECURITY: every container on this network is trusted to set `CF-Connecting-IP`, so a compromised or
  careless service there can spoof client IPs and bypass per-IP rate limits. Adding any service to the
  `vimpac` network requires review. Do not publish extra ports from containers on it without review.
- The `app` port is published on `127.0.0.1` only, but such connections usually reach the container from the
  bridge gateway (10.89.77.1), which is inside the trusted /24. Local host users could therefore set
  `CF-Connecting-IP` too. Acceptable on a single-user Pi; if that changes, use a narrower list (for example
  a static cloudflared IP as a /32).

## Quick tunnel (temporary public URL, no account, no token)
A Cloudflare quick tunnel gives the dashboard a random `https://<words>.trycloudflare.com` URL without a
domain, a Cloudflare account or a token. Files: `docker-compose.quick-tunnel.yml`, `scripts/quick-tunnel.sh`.

WARNING: while it runs, the dashboard is reachable from the whole internet by anyone who has the URL.
- The URL is random, changes on every start, and is NOT protected by Cloudflare Access. Only the app's own
  login, rate limit and audit log protect it.
- Quick tunnels are temporary and have no SLA (Cloudflare may stop or limit them at any time). Use it for a
  demo, not as the permanent route (the named tunnel in `docker-compose.yml` is that).
- Step 1: create a user first (the script never creates users or passwords):
  `docker compose -f infrastructure/docker-compose.yml exec app python -m app.manage create-user <name>`
  (the app must be running; for a first user run `docker compose -f infrastructure/docker-compose.yml up -d app`).
- Step 2: `make quick-tunnel-up`. It starts the app (no allowed origin), starts the tunnel, waits up to 90 s
  (`QUICK_TUNNEL_TIMEOUT`) for the URL, validates it strictly, recreates the app with
  `VIMPAC_ALLOWED_ORIGINS` set to exactly that URL (ADR 0004), and prints the URL. Print it again with
  `bash scripts/quick-tunnel.sh url`. The URL is never written to a file.
- Stop: `make quick-tunnel-down` (removes the tunnel container and recreates the app with an empty origin list).
- Validate without network: `make quick-tunnel-config`.
- Dev/demo without a sensor (for example Docker Desktop on a dev PC): `VIMPAC_NO_SENSOR=1 make quick-tunnel-up`
  (also for `url` and `down`). This adds `docker-compose.no-sensor.yml`, which removes the `/dev/i2c-1` mapping
  (and any `group_add`) from `app` with the Compose `!reset` tag (needs Compose >= 2.24.4). Without a sensor the
  API runs with null services and serves no live data. Dev/demo only: never use it on the real Pi, whose
  behaviour is defined by the unchanged base file. Manual start: `docker compose -f infrastructure/docker-compose.yml
  -f infrastructure/docker-compose.no-sensor.yml up -d app`.
- Token guard: the named tunnel's `${CLOUDFLARED_TUNNEL_TOKEN:?}` guard is unchanged. Compose interpolates the
  whole base file, so the script passes a non-secret placeholder and the override moves the named `cloudflared`
  service behind the `named-tunnel` profile; only `app` and `cloudflared-quick` are started, by name.
  Do not run plain `docker compose -f docker-compose.yml -f docker-compose.quick-tunnel.yml up` by hand.
- `cloudflared-quick` joins the trusted `vimpac` network (see the SECURITY note above); it is the only addition.
- Unverified (not tested, no Cloudflare contact made): WebSocket behaviour through quick tunnels (Cloudflare
  documents limits for quick tunnels, e.g. no SSE); `read_only: true` for cloudflared-quick; the exact
  cloudflared log format of the URL; the `VIMPAC_ALLOWED_ORIGINS` name against the final app code. See
  `docs/hardware-checklist.md`.
