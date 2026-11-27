# VIMPAC API image. Target: linux/arm64 (Raspberry Pi 5). Owner: infra-devops.
# Build context is apps/api. tools/ (provision-device.py) is NOT copied into this image.
# TBD: pin the base image by digest before release (tag is pinned to an exact Python version).

# ---- builder: resolve and install dependencies into a venv ----
FROM python:3.11.9-slim-bookworm AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements.txt /tmp/requirements.txt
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
COPY app ./app

USER vimpac
VOLUME ["/data"]
EXPOSE 8000

# Uses the standard library only. Endpoint is defined in contracts/openapi.yaml (/api/v1/health).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"]

# TBD(backend-api): app/main.py does not exist yet; the container will exit until it does.
# The server command (and any ASGI server dependency) needs the user's approval, see CLAUDE.md.
CMD ["python", "-m", "app.main"]
