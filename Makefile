# Owner: infra-devops. App targets stay placeholders until app code exists.
.PHONY: dev test lint build-arm64 check-secrets compose-config

dev:
	@echo "placeholder: no app code yet"

# Runs only the tools/ tests for now (stdlib unittest, no new dependency).
test:
	python -m unittest discover -s tools -p "test_*.py"
	bash scripts/test-check-secrets.sh
	@echo "note: apps/api tests do not exist yet"

lint:
	@echo "placeholder: formatter/linter TBD (needs user approval for new deps)"

# Needs Docker buildx (and QEMU when building on a non-arm64 machine).
build-arm64:
	docker buildx build --platform linux/arm64 -t vimpac-api:local apps/api

# Validates compose with the real .env (ENV_FILE). Fails if .env is missing or CLOUDFLARED_TUNNEL_TOKEN is
# unset/empty (compose ":?" check), which a syntax-only check would miss. Never prints values.
# Always run compose with the same flag: docker compose --env-file .env -f infrastructure/docker-compose.yml ...
ENV_FILE ?= .env
compose-config:
	@test -f $(ENV_FILE) || { echo "compose-config: $(ENV_FILE) not found (provision the device first)"; exit 1; }
	@docker compose --env-file $(ENV_FILE) -f infrastructure/docker-compose.yml config -q

check-secrets:
	@bash scripts/check-secrets.sh
