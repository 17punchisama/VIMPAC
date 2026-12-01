"""Shared context and the authentication dependency used by every protected router."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import Request, WebSocket

from app.core.clientip import client_ip_from_headers
from app.core.config import Settings
from app.core.errors import ApiError
from app.core.ratelimit import RateLimiter
from app.core.security import hash_session_id
from app.interfaces import Services
from app.repositories import users as users_repo
from app.repositories.db import Database

COOKIE_NAME = "vimpac_session"


@dataclass
class AppContext:
    settings: Settings
    db: Database
    services: Services
    login_limiter: RateLimiter
    api_limiter: RateLimiter
    trusted_proxies: tuple = ()  # parsed IP networks (app.core.clientip)
    clock: Callable[[], float] = time.time  # epoch seconds; injectable for tests


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def authenticate(ctx: AppContext, session_id: str | None) -> dict[str, Any] | None:
    if not session_id:
        return None
    with ctx.db.read() as conn:
        row = users_repo.get_session_user(conn, hash_session_id(session_id))
    return dict(row) if row else None


def require_user(request: Request) -> dict[str, Any]:
    user = authenticate(get_ctx(request), request.cookies.get(COOKIE_NAME))
    if user is None:
        raise ApiError(401, "unauthorized", "authentication required")
    return user


def require_admin(request: Request) -> dict[str, Any]:
    """Recording, Wi-Fi and hotspot control need the super_admin role."""
    user = require_user(request)
    if user.get("role") != "super_admin":
        raise ApiError(403, "forbidden", "super_admin role required")
    return user


async def ws_user(ctx: AppContext, ws: WebSocket) -> dict[str, Any] | None:
    import anyio

    return await anyio.to_thread.run_sync(authenticate, ctx, ws.cookies.get(COOKIE_NAME))


def client_ip(request: Request) -> str:
    """Single source of the client address (rate limit, lockout): TCP peer, or CF-Connecting-IP when the
    peer is a configured trusted proxy. X-Forwarded-For is never used."""
    peer = request.client.host if request.client else None
    return client_ip_from_headers(peer, request.headers, get_ctx(request).trusted_proxies)


STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def origin_allowed(settings: Settings, origin: str | None) -> bool:
    """ADR 0004: exact match against the configured origins. A missing Origin is rejected (fail closed):
    browsers always send Origin on cross-site POST/PUT/PATCH/DELETE and on WebSocket upgrades, so only
    non-browser clients omit it and they can send the header explicitly. An empty allowed list rejects all."""
    if not origin:
        return False
    return origin.strip().lower() in settings.effective_allowed_origins()
