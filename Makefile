# Owner: infra-devops. App targets stay placeholders until app code exists.
.PHONY: dev test lint build-arm64 check-secrets compose-config

dev:
	@echo "placeholder: no app code yet"

# Runs only the tools/ tests for now (stdlib unittest, no new dependency).
test:
	python -m unittest discover -s tools -p "test_*.py"
	@echo "note: apps/api tests do not exist yet"

lint:
	@echo "placeholder: formatter/linter TBD (needs user approval for new deps)"

# Needs Docker buildx (and QEMU when building on a non-arm64 machine).
build-arm64:
	docker buildx build --platform linux/arm64 -t vimpac-api:local apps/api

# Validates the compose file against .env.example (placeholders) without needing or touching a real .env.
compose-config:
	@sed 's#\.\./\.env$$#../.env.example#' infrastructure/docker-compose.yml > infrastructure/.compose-check.yml; \
	docker compose -f infrastructure/.compose-check.yml config -q; rc=$$?; \
	rm -f infrastructure/.compose-check.yml; exit $$rc

check-secrets:
	@bash scripts/check-secrets.sh
