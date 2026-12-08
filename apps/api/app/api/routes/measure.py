"""Measure screens: machines/sessions history and the live measurement (contracts/openapi.yaml, tag measure)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Response

from app.api.deps import AppContext, get_ctx, require_user
from app.api.schemas_measure import LiveSetupRequest, LiveStartRequest, MeasureMachineIn, MeasureSessionIn
from app.core.errors import ApiError
from app.live.measurer import LiveBusy
from app.repositories import audit
from app.repositories import measure as measure_repo

router = APIRouter(tags=["measure"], dependencies=[Depends(require_user)])


def _synced(ctx: AppContext) -> bool:
    return ctx.services.clock.time_synced()


@router.get("/measure/history")
def history(ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        return measure_repo.history(conn)


@router.post("/measure/machines", status_code=200)
def register_machine(
    body: MeasureMachineIn,
    response: Response,
    user: dict[str, Any] = Depends(require_user),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, Any]:
    with ctx.db.transaction() as conn:
        created = measure_repo.upsert_machine(conn, body.model_dump())
        audit.write(
            conn,
            user["id"],
            "measure.machine_save",
            target=body.id,
            detail="new" if created else "update",
            time_synced=_synced(ctx),
        )
    if created:
        response.status_code = 201
    return {"id": body.id, "created": created}


@router.post("/measure/sessions", status_code=201)
def save_session(
    body: MeasureSessionIn, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    try:
        datetime.fromisoformat(body.at.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(422, "validation_error", "invalid request: at") from None
    with ctx.db.transaction() as conn:
        if not measure_repo.machine_exists(conn, body.machine_id):
            raise ApiError(404, "not_found", "machine not found")
        sid = measure_repo.add_session(conn, body.model_dump(), by=user["username"], time_synced=_synced(ctx))
        audit.write(conn, user["id"], "measure.session_save", target=body.machine_id, time_synced=_synced(ctx))
    return {"id": sid}


@router.delete("/measure/machines/{machine_id}/sessions")
def delete_day(
    machine_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,31}$")],
    day: Annotated[str, Query(alias="date", pattern=r"^\d{4}-\d{2}-\d{2}$")],
    user: dict[str, Any] = Depends(require_user),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, int]:
    """Delete one machine's measurements of one day (UTC+7), e.g. to measure that day again.

    super_admin deletes the whole day; anyone else only the measurements they saved themselves."""
    try:
        d = date.fromisoformat(day)
    except ValueError:
        raise ApiError(422, "validation_error", "invalid request: date") from None
    with ctx.db.transaction() as conn:
        if not measure_repo.machine_exists(conn, machine_id):
            raise ApiError(404, "not_found", "machine not found")
        only_by = None if user.get("role") == "super_admin" else user["username"]
        n, kept = measure_repo.delete_day(conn, machine_id, d, only_by=only_by)
        audit.write(
            conn,
            user["id"],
            "measure.sessions_delete_day",
            target=machine_id,
            detail=f"date={d.isoformat()} deleted={n} kept={kept}" + ("" if only_by is None else " own_only"),
            time_synced=_synced(ctx),
        )
    return {"deleted": n, "kept": kept}


# ---- live ----


@router.post("/measure/live/start", status_code=202)
def live_start(
    body: LiveStartRequest, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, str]:
    if body.gyro and user.get("role") != "super_admin":
        raise ApiError(403, "forbidden", "super_admin role required")
    try:
        ctx.services.live_measure.start({"rpm": body.rpm, "supply_hz": body.supply_hz}, gyro=body.gyro)
    except LiveBusy:
        raise ApiError(409, "sensor_busy", "the sensor is used by a recording") from None
    with ctx.db.transaction() as conn:
        audit.write(
            conn, user["id"], "measure.live_start", detail="gyro" if body.gyro else None, time_synced=_synced(ctx)
        )
    return {"status": "starting"}


@router.post("/measure/live/setup")
def live_setup(
    body: LiveSetupRequest, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    """Change rpm / supply frequency of the running session without restarting (no new levelling)."""
    setup = {"rpm": body.rpm, "supply_hz": body.supply_hz}
    if not ctx.services.live_measure.update_setup(setup):
        raise ApiError(409, "not_running", "live measuring is not running")
    with ctx.db.transaction() as conn:
        audit.write(
            conn,
            user["id"],
            "measure.live_setup",
            detail=f"rpm={body.rpm} supply_hz={body.supply_hz}",
            time_synced=_synced(ctx),
        )
    return setup


@router.get("/measure/live/frame")
def live_frame(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    out = ctx.services.live_measure.frame()
    out["model_loaded"] = ctx.services.live_measure.predictor is not None
    return out


@router.post("/measure/live/stop", status_code=204)
def live_stop(ctx: AppContext = Depends(get_ctx)) -> Response:
    ctx.services.live_measure.stop()
    return Response(status_code=204)
