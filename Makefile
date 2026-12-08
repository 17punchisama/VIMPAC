# Owner: infra-devops.
.PHONY: ml-test lan-up lan-down lan-config dev test lint web-build build-arm64 check-secrets compose-config compose-config-real quick-tunnel-up quick-tunnel-down quick-tunnel-config

dev:
	@echo "placeholder: no app code yet"

# test: runs everything it can and prints what it skipped (a missing tool never fails the target, never silent).
# Needs bash for scripts/. Web tests need node and npm plus a prior `npm ci` in apps/web.
test:
	python -m unittest discover -s tools -p "test_*.py"
	bash scripts/test-check-secrets.sh
	bash scripts/test-quick-tunnel.sh
	bash scripts/test-timesync.sh
	cd apps/api && python -m pytest -q
	@if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then 	  if [ -d apps/web/node_modules ]; then cd apps/web && npm test; 	  else echo "SKIPPED web tests: apps/web/node_modules missing (run: cd apps/web && npm ci)"; fi; 	else echo "SKIPPED web tests: node/npm not found"; fi

# lint: ruff check + ruff format --check on apps/api (ruff comes from apps/api/requirements-dev.txt).
lint:
	@if python -m ruff --version >/dev/null 2>&1; then 	  cd apps/api && python -m ruff check . && python -m ruff format --check .; 	else echo "SKIPPED lint: ruff not installed (run: pip install -r apps/api/requirements-dev.txt)"; fi

# web-build: static dashboard into apps/web/dist (the Docker image builds it itself; this is for local checks).
web-build:
	@if command -v npm >/dev/null 2>&1; then cd apps/web && npm ci && npm run build; 	else echo "SKIPPED web-build: node/npm not found"; exit 1; fi

# Needs Docker buildx (and QEMU when building on a non-arm64 machine). Context is the repo root.
build-arm64:
	docker buildx build --platform linux/arm64 -f apps/api/Dockerfile -t vimpac-api:local .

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

# LAN / hotspot mode (no domain, no tunnel): http://vimpac.local. See docs/pi-setup.md.
lan-up:
	@bash scripts/lan.sh up

lan-down:
	@bash scripts/lan.sh down

# Validation only (dummy I2C_GID, no containers started).
lan-config:
	@I2C_GID=998 bash scripts/lan.sh config

# ml-test: synthetic end-to-end check of the 4-class pipeline (collect CSV -> train -> ONNX -> API predictor).
# Needs torch, xgboost, onnxmltools, scikit-learn, pandas, onnxruntime on the development machine (skips if missing).
ml-test:
	python -m pytest ml/tests -q
