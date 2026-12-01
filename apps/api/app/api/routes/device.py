"""Device, sensor config, model info, network, live WebSocket and health."""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from app.api.deps import AppContext, get_ctx, origin_allowed, require_admin, require_user, ws_user
from app.api.schemas import (
    DeviceInfo,
    DeviceStatus,
    ModelInfo,
    NetworkStatus,
    SensorConfig,
    WifiConnectRequest,
)
from app.api.schemas_measure import HotspotRequest, WifiSavedConnectRequest
from app.core.errors import ApiError
from app.interfaces import WifiNotImplemented, WifiUnavailable
from app.repositories import audit, data
from app.repositories import machines as machines_repo

public = APIRouter(tags=["health"])
router = APIRouter(dependencies=[Depends(require_user)])


@public.get("/health")
def health(ctx: AppContext = Depends(get_ctx)) -> JSONResponse:
    try:
        with ctx.db.read() as conn:
            conn.execute("SELECT 1").fetchone()
    except Exception:  # noqa: BLE001 - the response must not leak details
        return JSONResponse({"status": "error"}, status_code=503)
    return JSONResponse({"status": "ok"})


def device_info(ctx: AppContext) -> dict[str, Any]:
    # sensor_model: TBD, confirm on the Pi (contract). The MPU6050 is the planned part, not yet verified.
    return {"device_id": ctx.settings.device_id, "domain": ctx.settings.domain, "sensor_model": "MPU6050"}


@router.get("/device", response_model=DeviceInfo, tags=["device"])
def get_device(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return device_info(ctx)


@router.get("/device/status", response_model=DeviceStatus, tags=["device"])
def device_status(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    with ctx.db.read() as conn:
        active = machines_repo.get_active(conn)
        state = machines_repo.derive_state(conn, active, ctx.settings.recent_window_seconds) if active else None
        last = machines_repo.last_update(conn, active["id"]) if active else None
    return {
        "active_machine_id": active["id"] if active else None,
        "state": state,
        "last_update": last,
        "time_synced": ctx.services.clock.time_synced(),
        "sensor_ok": ctx.services.sensor.sensor_ok(),
        "remote_ok": ctx.services.remote.remote_connected(),
    }


def _sensor_config(ctx: AppContext, conn: Any) -> dict[str, Any]:
    return {
        "sample_rate_hz": data.get_setting(conn, "sensor.sample_rate_hz", ctx.settings.default_sample_rate_hz),
        "range_g": data.get_setting(conn, "sensor.range_g", ctx.settings.default_range_g),
    }


@router.get("/sensors/config", response_model=SensorConfig, tags=["sensors"])
def get_sensor_config(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    with ctx.db.read() as conn:
        return _sensor_config(ctx, conn)


@router.put("/sensors/config", response_model=SensorConfig, tags=["sensors"])
def put_sensor_config(
    body: SensorConfig, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    with ctx.db.transaction() as conn:
        if machines_repo.collecting_baseline(conn) is not None:
            raise ApiError(409, "baseline_collecting", "cannot change sensor config while collecting a baseline")
        data.set_setting(conn, "sensor.sample_rate_hz", body.sample_rate_hz)
        data.set_setting(conn, "sensor.range_g", body.range_g)
        audit.write(
            conn,
            user["id"],
            "sensors.config_update",
            detail=json.dumps({"sample_rate_hz": body.sample_rate_hz, "range_g": body.range_g}),
            time_synced=ctx.services.clock.time_synced(),
        )
    ctx.services.sensor.apply_config(body.sample_rate_hz, body.range_g)  # after commit: new capture session
    return {"sample_rate_hz": body.sample_rate_hz, "range_g": body.range_g}


@router.get("/sensors/latest", tags=["sensors"])
def latest(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    with ctx.db.read() as conn:
        cfg = _sensor_config(ctx, conn)
        active = machines_repo.get_active(conn)
    signal = ctx.services.sensor.latest_signal()
    out: dict[str, Any] = {"machine_id": active["id"] if active else None, "sample_rate_hz": cfg["sample_rate_hz"]}
    out["axes"] = (signal or {}).get("axes", {})
    return out


@router.get("/models/active", response_model=ModelInfo, tags=["detector"])
def active_model(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    model = ctx.services.models.active_model()
    if model is None:
        raise ApiError(404, "not_found", "no model loaded")
    return {"model_name": model.model_name, "version": model.version, "checksum_ok": model.checksum_ok}


# ---- network (host service over a local socket; fixed command set) ----


@router.get("/network/status", response_model=NetworkStatus, tags=["network"])
def network_status(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    connected, ssid = False, None
    if ctx.services.wifi is not None:
        try:
            st = ctx.services.wifi.status()
            connected, ssid = st.connected, st.ssid
        except WifiUnavailable:
            pass  # host service down: report not connected, no internals
    return {"wifi_connected": connected, "ssid": ssid, "remote_connected": ctx.services.remote.remote_connected()}


def _not_implemented() -> ApiError:
    return ApiError(501, "not_implemented", "Wi-Fi management from the web is not available in the MVP")


@router.get("/network/wifi/scan", tags=["network"])
def wifi_scan(_: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    if ctx.services.wifi is None:
        raise _not_implemented()
    try:
        return ctx.services.wifi.scan()
    except WifiNotImplemented:
        raise _not_implemented() from None
    except WifiUnavailable:
        raise ApiError(503, "host_unavailable", "host service unavailable") from None


@router.post("/network/wifi/connect", status_code=202, tags=["network"])
def wifi_connect(
    body: WifiConnectRequest, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> dict[str, str]:
    # The password is passed straight to the host client and never stored, logged or audited (SSID only).
    # The attempt is audited (and committed) BEFORE the call, the outcome after it.
    synced = ctx.services.clock.time_synced()
    with ctx.db.transaction() as conn:
        audit.write(conn, user["id"], "network.wifi_connect", target=body.ssid, detail="attempt", time_synced=synced)
    outcome = "accepted"
    try:
        if ctx.services.wifi is None:
            raise WifiNotImplemented()
        ctx.services.wifi.connect(body.ssid, body.password or "")
    except WifiNotImplemented:
        outcome = "not_implemented"
    except WifiUnavailable:
        outcome = "host_unavailable"
    except Exception:
        outcome = "error"
        raise
    finally:
        with ctx.db.transaction() as conn:
            audit.write(
                conn, user["id"], "network.wifi_connect.result", target=body.ssid, detail=outcome, time_synced=synced
            )
    if outcome == "not_implemented":
        raise _not_implemented()
    if outcome == "host_unavailable":
        raise ApiError(503, "host_unavailable", "host service unavailable")
    return {"status": "accepted"}


def _wifi_call(ctx: AppContext, fn: str, *args: Any) -> Any:
    if ctx.services.wifi is None:
        raise _not_implemented()
    try:
        return getattr(ctx.services.wifi, fn)(*args)
    except WifiNotImplemented:
        raise _not_implemented() from None
    except WifiUnavailable:
        raise ApiError(503, "host_unavailable", "host service unavailable") from None
    except ValueError:
        raise ApiError(422, "validation_error", "invalid request") from None


@router.get("/network/overview", tags=["network"])
def network_overview(
    user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    """Everything the Network screen shows. Saved networks are listed for super_admin only."""
    out: dict[str, Any] = {
        "ssid": None,
        "connected": False,
        "signal": None,
        "ip": None,
        "hostname": None,
        "remote_connected": ctx.services.remote.remote_connected(),
        "hotspot": {"ssid": None, "on": False, "ip": None},
        "saved": [],
    }
    wifi = ctx.services.wifi
    if wifi is None:
        return out
    try:
        st = wifi.status()
        out["connected"], out["ssid"] = st.connected, st.ssid
        info = wifi.info()
        out.update(ip=info["ip"], hostname=info["hostname"], signal=info["signal"])
        out["hotspot"] = {"ssid": info["hotspot_ssid"], "on": info["hotspot_on"], "ip": info["hotspot_ip"]}
        if user.get("role") == "super_admin":
            out["saved"] = wifi.saved()
    except (WifiUnavailable, WifiNotImplemented):
        pass  # host service down: report what we know, no internals
    return out


@router.post("/network/wifi/saved/connect", status_code=202, tags=["network"])
def wifi_saved_connect(
    body: WifiSavedConnectRequest, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> dict[str, str]:
    synced = ctx.services.clock.time_synced()
    with ctx.db.transaction() as conn:
        audit.write(conn, user["id"], "network.wifi_switch", target=body.ssid, time_synced=synced)
    _wifi_call(ctx, "activate", body.ssid)
    return {"status": "accepted"}


@router.post("/network/hotspot", status_code=202, tags=["network"])
def hotspot(
    body: HotspotRequest, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> dict[str, str]:
    synced = ctx.services.clock.time_synced()
    with ctx.db.transaction() as conn:
        audit.write(conn, user["id"], "network.hotspot", target="on" if body.on else "off", time_synced=synced)
    _wifi_call(ctx, "hotspot", body.on)
    return {"status": "accepted"}


# ---- live WebSocket ----

# WebSocket routes cannot use the HTTP auth dependency, so /live authenticates the upgrade itself.
ws_router = APIRouter()


@ws_router.websocket("/live")
async def live_ws(ws: WebSocket) -> None:
    ctx: AppContext = ws.app.state.ctx
    if not origin_allowed(ctx.settings, ws.headers.get("origin")):
        await ws.close(code=1008)  # ADR 0004: rejected before accept => HTTP 403
        return
    user = await ws_user(ctx, ws)
    if user is None:
        await ws.close(code=1008)  # before accept: the client sees a rejected upgrade (HTTP 403)
        return
    await ws.accept()
    frames = ctx.services.live.subscribe()

    async def pump() -> None:
        async for frame in frames:
            if frame:
                await ws.send_json(frame)

    async def drain() -> None:
        while True:  # client messages are ignored; this only detects disconnect
            await ws.receive_text()

    tasks = [asyncio.create_task(pump()), asyncio.create_task(drain())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                await t
        with contextlib.suppress(RuntimeError):
            await ws.close()
