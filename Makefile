# Owner: infra-devops. App targets stay placeholders until app code exists.
.PHONY: dev test lint build-arm64 check-secrets compose-config compose-config-real quick-tunnel-up quick-tunnel-down quick-tunnel-config

dev:
	@echo "placeholder: no app code yet"

# Runs only the tools/ tests for now (stdlib unittest, no new dependency).
test:
	python -m unittest discover -s tools -p "test_*.py"
	bash scripts/test-check-secrets.sh
	bash scripts/test-quick-tunnel.sh
	@echo "note: apps/api tests do not exist yet"

lint:
	@echo "placeholder: formatter/linter TBD (needs user approval for new deps)"

# Needs Docker buildx (and QEMU when building on a non-arm64 machine).
build-arm64:
	docker buildx build --platform linux/arm64 -t vimpac-api:local apps/api

# compose-config: works on a fresh checkout/CI. Validates with a generated dummy env file (dummy values only)
# in a temp dir that is deleted afterwards. Never touches the real .env. Needs Compose >= 2.24.
compose-config:
	@bash scripts/compose-config.sh

# compose-config-real: validates with the real .env (ENV_FILE). Fails if .env is missing or
# CLOUDFLARED_TUNNEL_TOKEN is unset/empty (compose ":?" check). Never prints values.
# Always run compose with the same flag: docker compose --env-file .env -f infrastructure/docker-compose.yml ...
ENV_FILE ?= .env
compose-config-real:
	@test -f $(ENV_FILE) || { echo "compose-config-real: $(ENV_FILE) not found (provision the device first)"; exit 1; }
	@docker compose --env-file $(ENV_FILE) -f infrastructure/docker-compose.yml config -q

check-secrets:
	@bash scripts/check-secrets.sh

# Quick tunnel: TEMPORARY exposure of the dashboard to the internet at a random trycloudflare.com URL.
# quick-tunnel-up contacts Cloudflare and publishes the dashboard: run it only when you mean to.
quick-tunnel-up:
	@bash scripts/quick-tunnel.sh up

quick-tunnel-down:
	@bash scripts/quick-tunnel.sh down

# Validation only: dummy values, no network, no containers.
quick-tunnel-config:
	@bash scripts/quick-tunnel-config.sh
