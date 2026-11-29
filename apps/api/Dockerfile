# VIMPAC API image. Target: linux/arm64 (Raspberry Pi 5). Owner: infra-devops.
# Build context is the REPO ROOT (apps/web is outside apps/api). Build with:
#   docker buildx build --platform linux/arm64 -f apps/api/Dockerfile -t vimpac-api:local .
# The root .dockerignore is an allowlist: only apps/api/app, apps/api/requirements.txt and the apps/web sources
# reach the build. tools/, .env, .git, .claude, docs, tests, node_modules and dist are never sent.
# TBD: pin the base image by digest before release (tag is pinned to an exact Python version).

# ---- web: build the dashboard static files. Node exists in this stage only, never in the runtime image. ----
# Output is platform independent, so it runs on the build host's native platform (no QEMU for Node).
FROM --platform=$BUILDPLATFORM node:24.11.1-bookworm-slim AS web
WORKDIR /build/apps/web
ENV npm_config_update_notifier=false npm_config_fund=false npm_config_audit=false
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
RUN npm run build

# ---- builder: resolve and install dependencies into a venv ----
FROM python:3.11.9-slim-bookworm AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
# Runtime dependencies only (requirements.txt). requirements-dev.txt (pytest/httpx/ruff) is never copied.
COPY apps/api/requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/pip install -r /tmp/requirements.txt

# ---- runtime: no compilers, non-root ----
FROM python:3.11.9-slim-bookworm AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

# Fixed uid/gid so host-side group ownership (data volume, Wi-Fi socket) can match. TBD: confirm on Pi.
RUN groupadd --system --gid 10001 vimpac \
    && useradd --system --uid 10001 --gid vimpac --no-create-home --shell /usr/sbin/nologin vimpac \
    && mkdir /data && chown vimpac:vimpac /data

COPY --from=builder /opt/venv /opt/venv
WORKDIR /srv
COPY apps/api/app ./app
# Static dashboard (read by the API when VIMPAC_WEB_DIR is set and contains index.html).
COPY --from=web --chown=vimpac:vimpac /build/apps/web/dist /app/web
ENV VIMPAC_WEB_DIR=/app/web

USER vimpac
VOLUME ["/data"]
EXPOSE 8000

# Uses the standard library only. Endpoint is defined in contracts/openapi.yaml (/api/v1/health).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"]

# TBD(backend-api): app/main.py does not exist yet; the container will exit until it does.
# The server command (and any ASGI server dependency) needs the user's approval, see CLAUDE.md.
CMD ["python", "-m", "app.main"]
