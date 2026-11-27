# Placeholder targets: there is no code yet. Owner: infra-devops.
.PHONY: dev test lint build-arm64 check-secrets

dev:
	@echo "placeholder: no code yet"

test:
	@echo "placeholder: no code yet"

lint:
	@echo "placeholder: no code yet (formatter/linter TBD, needs user approval for new deps)"

build-arm64:
	@echo "placeholder: no code yet (target: docker buildx --platform linux/arm64)"

check-secrets:
	@bash scripts/check-secrets.sh
