"""Calibration screens (super_admin): the reference sensor read through an ADS1115 (tag calibration)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response

from app.api.deps import AppContext, get_ctx, require_admin
from app.api.schemas_calibration import HsConfigIn, HsStartRequest
from app.calibration.hs import HsError
from app.core.errors import ApiError
from app.repositories import audit
from app.repositories import hs as hs_repo
from app.repositories import measure as measure_repo

router = APIRouter(tags=["calibration"], dependencies=[Depends(require_admin)])


def _synced(ctx: AppContext) -> bool:
    return ctx.services.clock.time_synced()


@router.get("/calibration/hs/config")
def hs_config(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.services.hs.config.load()  # type: ignore[no-any-return]


@router.put("/calibration/hs/config")
def hs_save_config(
    body: HsConfigIn, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    try:
        saved = ctx.services.hs.config.save(body.model_dump())
    except HsError:
        raise ApiError(422, "validation_error", "invalid request: the two points must differ") from None
    with ctx.db.transaction() as conn:
        audit.write(conn, user["id"], "calibration.hs_config", time_synced=_synced(ctx))
    return saved  # type: ignore[no-any-return]


@router.post("/calibration/hs/start", status_code=202)
def hs_start(
    body: HsStartRequest, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> dict[str, str]:
    with ctx.db.transaction() as conn:
        if body.machine_id and not measure_repo.machine_exists(conn, body.machine_id):
            raise ApiError(404, "not_found", "machine not found")
        audit.write(
            conn,
            user["id"],
            "calibration.hs_start",
            target=body.machine_id,
            detail="live" if body.duration_s is None else None,
            time_synced=_synced(ctx),
        )
    ctx.services.hs.start(
        {
            "duration_s": body.duration_s,
            "point": body.point.strip(),
            "machine_id": body.machine_id,
            "by": user["username"],
            "time_synced": _synced(ctx),
        }
    )
    return {"status": "starting"}


@router.get("/calibration/hs/frame")
def hs_frame(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.services.hs.frame()  # type: ignore[no-any-return]


@router.post("/calibration/hs/stop", status_code=204)
def hs_stop(ctx: AppContext = Depends(get_ctx)) -> Response:
    ctx.services.hs.stop()
    return Response(status_code=204)


@router.get("/calibration/hs/readings")
def hs_readings(ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        return hs_repo.list_all(conn)


@router.delete("/calibration/hs/readings/{reading_id}", status_code=204)
def hs_delete_reading(
    reading_id: int, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> Response:
    with ctx.db.transaction() as conn:
        if not hs_repo.delete(conn, reading_id):
            raise ApiError(404, "not_found", "reading not found")
        audit.write(conn, user["id"], "calibration.hs_delete", target=str(reading_id), time_synced=_synced(ctx))
    return Response(status_code=204)
