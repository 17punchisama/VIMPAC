# infrastructure

Compose stack for one Pi (`docker-compose.yml`) and host-side scripts (`host/`). Owner: infra-devops.
Validate without a device: `bash scripts/compose-config.sh`.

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
