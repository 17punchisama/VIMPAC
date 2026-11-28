"""Static serving of the built dashboard (Vite output) from the directory named by VIMPAC_WEB_DIR.

SECURITY NOTE (deliberate, reviewed exception to "every page and endpoint is authenticated"):
the static bundle (index.html + hashed assets) is served WITHOUT a session, because the login screen
must load before anyone can authenticate. The bundle holds no data and no secrets; every data endpoint
under /api/v1 still requires a session. Nothing else is unauthenticated except POST /api/v1/auth/login
and GET /api/v1/health. The catch-all route below is the single allowlisted entry (STATIC_ROUTE_PATH).

Only regular files inside the web directory are served (no directory listing, no traversal, no symlinks
leaving the directory), only for GET/HEAD. When VIMPAC_WEB_DIR is unset or lacks index.html, nothing is
registered and the API behaves exactly as before.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse

from app.core.errors import error_response

log = logging.getLogger("vimpac.api")

STATIC_ROUTE_PATH = "/{static_path:path}"  # the one deliberately unauthenticated route (see module docstring)
# Paths that belong to the API and must never fall back to HTML (also keeps the JSON 404).
RESERVED_PREFIXES = ("api", "live")

# The built bundle loads only same-origin script/css and makes same-origin fetch/WebSocket calls; it has no
# inline script/style, no data: or external URLs (checked against the Vite build).
STATIC_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
API_CSP = "default-src 'none'; frame-ancestors 'none'"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
IMMUTABLE = "public, max-age=31536000, immutable"
NO_CACHE = "no-cache"

_MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}


def resolve_web_dir(raw: str) -> Path | None:
    """Return the resolved web dir if it exists and holds a real index.html inside it, else None."""
    if not raw:
        return None
    try:
        root = Path(raw).resolve(strict=True)
        index = (root / "index.html").resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None
    if not root.is_dir() or not index.is_file() or not index.is_relative_to(root):
        return None
    return root


def _safe_parts(static_path: str) -> list[str] | None:
    """Split a request path into segments, or None if it is not a plain relative path inside the root."""
    if "\x00" in static_path or "\\" in static_path or static_path.startswith("/"):
        return None
    parts = [p for p in static_path.split("/") if p != ""]
    for p in parts:
        # "." / ".." and every dotfile (e.g. .vite/), drive-like or control characters are refused.
        if p.startswith(".") or ":" in p or any(ord(c) < 32 for c in p):
            return None
    return parts


def _lookup(root: Path, parts: list[str]) -> Path | None:
    candidate = root.joinpath(*parts)
    try:
        real = candidate.resolve(strict=True)  # follows symlinks
    except (OSError, RuntimeError, ValueError):
        return None
    if not real.is_relative_to(root) or not real.is_file():
        return None
    return real


def install_static(app: FastAPI, web_dir: str) -> bool:
    """Register the static catch-all if the web dir is usable. Returns whether static serving is on."""
    root = resolve_web_dir(web_dir)
    if root is None:
        if web_dir:
            log.info("static serving off: VIMPAC_WEB_DIR has no index.html")
        return False
    index = root / "index.html"

    def respond(path: Path, immutable: bool) -> Response:
        media = _MEDIA_TYPES.get(path.suffix.lower())
        headers = {"Cache-Control": IMMUTABLE if immutable else NO_CACHE, "Content-Security-Policy": STATIC_CSP}
        return FileResponse(path, media_type=media, headers=headers)

    async def serve(static_path: str, request: Request) -> Response:
        first = static_path.lstrip("/").split("/", 1)[0].lower()
        if first in RESERVED_PREFIXES:  # unknown API path: same JSON 404 as without static serving
            return error_response(404, "not_found", "request failed")
        if request.method not in ("GET", "HEAD"):
            return error_response(405, "method_not_allowed", "request failed", {"Allow": "GET, HEAD"})
        parts = _safe_parts(static_path)
        if parts is None:
            return error_response(404, "not_found", "request failed")
        if not parts:
            return respond(index, immutable=False)
        found = _lookup(root, parts)
        if found is not None:
            return respond(found, immutable=parts[0] == "assets")
        # SPA fallback only for page-like paths: missing assets / files with an extension stay 404.
        if parts[0] == "assets" or "." in parts[-1]:
            return error_response(404, "not_found", "request failed")
        return respond(index, immutable=False)

    app.add_api_route(
        STATIC_ROUTE_PATH,
        serve,
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    return True
