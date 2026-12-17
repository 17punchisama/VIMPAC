"""Calibration screens (super_admin): the reference sensor read through an ADS1115 (tag calibration)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response

from app.api.deps import AppContext, get_ctx, require_admin
from app.api.schemas_calibration import HsConfigIn, HsStartRequest
from app.calibration.hs import HsError
from app.core.errors import ApiError
from app.repositories import audit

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
        audit.write(conn, user["id"], "calibration.hs_config", detail=saved["quantity"], time_synced=_synced(ctx))
    return saved  # type: ignore[no-any-return]


@router.post("/calibration/hs/start", status_code=202)
def hs_start(
    body: HsStartRequest, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> dict[str, str]:
    ctx.services.hs.start({"rpm": body.rpm, "supply_hz": body.supply_hz})
    with ctx.db.transaction() as conn:
        audit.write(conn, user["id"], "calibration.hs_start", time_synced=_synced(ctx))
    return {"status": "starting"}


@router.get("/calibration/hs/frame")
def hs_frame(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.services.hs.frame()  # type: ignore[no-any-return]


@router.post("/calibration/hs/stop", status_code=204)
def hs_stop(ctx: AppContext = Depends(get_ctx)) -> Response:
    ctx.services.hs.stop()
    return Response(status_code=204)
