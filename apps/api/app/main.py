"""App factory and entry point (`python -m app.main`)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request, Response

from app.api.deps import STATE_CHANGING, AppContext, client_ip, origin_allowed
from app.api.routes import auth, calibration, collect, device, machines, measure
from app.calibration.hs import HsConfigStore, HsMeasurer, open_ads1115
from app.collect.manager import CollectManager
from app.core.clientip import parse_trusted_proxies
from app.core.config import Settings
from app.core.errors import error_response, install_error_handlers
from app.core.ratelimit import RateLimiter
from app.core.security import configure_gate
from app.interfaces import FixedClock, NullSensor, Services, UnixSocketWifi
from app.live.measurer import LiveMeasurer
from app.live.probe import ProbeSensor
from app.models.predictor import Predictor
from app.repositories import data
from app.repositories import hs as hs_repo
from app.repositories.db import Database
from app.web_static import API_CSP, SECURITY_HEADERS, install_static

log = logging.getLogger("vimpac.api")
API_PREFIX = "/api/v1"


def run_retention_once(ctx: AppContext) -> dict[str, int]:
    with ctx.db.transaction() as conn:
        st = ctx.settings
        return data.run_retention(
            conn,
            st.retention_days,
            st.raw_capture_max_count,
            audit_days=st.audit_retention_days,
            audit_max_rows=st.audit_max_rows,
            login_failed_max_rows=st.audit_login_failed_max_rows,
            loginfail_max_keys=st.loginfail_max_keys,
        )


async def _retention_loop(ctx: AppContext) -> None:
    while True:
        try:
            deleted = await asyncio.to_thread(run_retention_once, ctx)
            log.info("retention: %s", deleted)
        except Exception as exc:  # noqa: BLE001 - keep the job alive; log type only
            log.error("retention failed: %s", type(exc).__name__)
        await asyncio.sleep(ctx.settings.retention_interval_seconds)


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if services is None:
        services = Services(clock=FixedClock(settings.time_synced), wifi=UnixSocketWifi(settings.wifi_socket_path))
    if services.collect is None:
        services.collect = CollectManager(settings.collect_dir)
    if services.live_measure is None:
        services.live_measure = LiveMeasurer(
            predictor=Predictor.load(settings.models_dir) if settings.models_dir else None,
            noise_profile_dir=settings.collect_dir,
        )
    db = Database(settings.db_path, settings.busy_timeout_ms)
    db.migrate()
    if services.hs is None:

        def store_hs(setup: dict[str, Any], result: dict[str, Any]) -> int:
            with db.transaction() as conn:
                return hs_repo.add(conn, setup, result, setup["by"], setup["time_synced"])

        services.hs = HsMeasurer(
            HsConfigStore(settings.collect_dir), lambda: open_ads1115(settings.hs_i2c_bus), store_hs
        )
    # One sensor, two users: a recording ends a running live session; live cannot start during a recording.
    services.live_measure.collect_busy = services.collect.busy
    services.collect.before_start = services.live_measure.stop
    if isinstance(services.sensor, NullSensor) and settings.real_sensor:
        services.sensor = ProbeSensor(busy=lambda: services.collect.busy() or services.live_measure.running())
    configure_gate(settings.hash_concurrency, settings.hash_wait_seconds)
    ctx = AppContext(
        settings=settings,
        db=db,
        services=services,
        login_limiter=RateLimiter(settings.login_rate_limit, settings.login_rate_window_seconds),
        api_limiter=RateLimiter(settings.api_rate_limit, settings.api_rate_window_seconds),
        trusted_proxies=parse_trusted_proxies(settings.trusted_proxies),
    )

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(_retention_loop(ctx))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    # No /docs, /redoc or /openapi.json: every endpoint except login and health must be authenticated.
    app = FastAPI(title="VIMPAC Device API", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.ctx = ctx
    if not settings.effective_allowed_origins():
        log.warning(
            "no allowed origins configured (VIMPAC_ALLOWED_ORIGINS/DEVICE_ID): state-changing requests are rejected"
        )
    install_error_handlers(app)

    @app.middleware("http")
    async def rate_limit_and_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        ip = client_ip(request)
        if not ctx.api_limiter.allow(ip):
            return error_response(
                429,
                "rate_limited",
                "too many requests",
                {"Retry-After": str(settings.api_rate_window_seconds), "Cache-Control": "no-store"},
            )
        if request.method in STATE_CHANGING and not origin_allowed(settings, request.headers.get("origin")):
            return error_response(403, "forbidden_origin", "origin not allowed", {"Cache-Control": "no-store"})
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-store")
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        response.headers.setdefault("Content-Security-Policy", API_CSP)
        return response

    routers = (
        auth.public,
        auth.protected,
        device.public,
        device.router,
        machines.router,
        collect.router,
        measure.router,
        calibration.router,
    )
    for r in (*routers, device.ws_router):
        app.include_router(r, prefix=API_PREFIX)
    # Must be last so the catch-all never shadows an API route. Deliberately unauthenticated (see web_static).
    install_static(app, settings.web_dir)
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()
    # Settings hold no secrets, but the app never logs request bodies, cookies or headers.
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, access_log=False)


if __name__ == "__main__":
    main()
