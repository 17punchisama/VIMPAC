"""Machines and the per-machine data under /machines/{machineId}/..."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import AppContext, get_ctx, require_user
from app.api.schemas import (
    AnomalyScore,
    BaselineStatus,
    BaselineStopRequest,
    CreateMachineRequest,
    DetectorSettings,
    DetectorSettingsRequest,
    Event,
    FeatureWindow,
    Machine,
    MachineSummary,
)
from app.core.clock import to_iso
from app.core.errors import ApiError
from app.repositories import audit, data
from app.repositories import machines as repo

router = APIRouter(tags=["machines"], dependencies=[Depends(require_user)])

_building: set[int] = set()  # baseline ids whose build is in progress (single process)
_building_lock = threading.Lock()


def _synced(ctx: AppContext) -> bool:
    return ctx.services.clock.time_synced()


def _need(conn: sqlite3.Connection, machine_id: int) -> sqlite3.Row:
    row = repo.get_row(conn, machine_id)
    if row is None:
        raise ApiError(404, "not_found", "machine not found")
    return row


def _iso(dt: datetime | None) -> str | None:
    return to_iso(dt) if dt else None


# ---- machines ----


@router.get("/machines", response_model=list[Machine])
def list_machines(ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        return repo.list_all(conn, ctx.settings.recent_window_seconds)


@router.post("/machines", status_code=201, response_model=Machine)
def create_machine(
    body: CreateMachineRequest, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    try:
        with ctx.db.transaction() as conn:
            mid = repo.create(conn, body.name)
            audit.write(conn, user["id"], "machines.create", target=str(mid), time_synced=_synced(ctx))
            return repo.as_dict(conn, repo.get_row(conn, mid), ctx.settings.recent_window_seconds)
    except sqlite3.IntegrityError:
        raise ApiError(409, "conflict", "machine name already exists") from None


@router.get("/machines/summary", response_model=MachineSummary)
def summary(ctx: AppContext = Depends(get_ctx)) -> dict[str, int]:
    out = {"normal": 0, "watch": 0, "anomaly": 0, "no_data": 0, "total": 0}
    with ctx.db.read() as conn:
        for m in repo.list_all(conn, ctx.settings.recent_window_seconds):
            out[m["state"]] += 1
            out["total"] += 1
    return out


@router.get("/machines/{machine_id}", response_model=Machine)
def get_machine(machine_id: int, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    with ctx.db.read() as conn:
        return repo.as_dict(conn, _need(conn, machine_id), ctx.settings.recent_window_seconds)


@router.patch("/machines/{machine_id}", response_model=Machine)
def rename_machine(
    machine_id: int,
    body: CreateMachineRequest,
    user: dict[str, Any] = Depends(require_user),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, Any]:
    try:
        with ctx.db.transaction() as conn:
            _need(conn, machine_id)
            repo.rename(conn, machine_id, body.name)
            audit.write(conn, user["id"], "machines.rename", target=str(machine_id), time_synced=_synced(ctx))
            return repo.as_dict(conn, repo.get_row(conn, machine_id), ctx.settings.recent_window_seconds)
    except sqlite3.IntegrityError:
        raise ApiError(409, "conflict", "machine name already exists") from None


@router.delete("/machines/{machine_id}", status_code=204)
def delete_machine(
    machine_id: int, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> Response:
    with ctx.db.transaction() as conn:
        row = _need(conn, machine_id)
        if row["active"] and repo.collecting_baseline(conn, machine_id):
            raise ApiError(409, "baseline_collecting", "machine is collecting a baseline")
        repo.delete(conn, machine_id)
        audit.write(conn, user["id"], "machines.delete", target=str(machine_id), time_synced=_synced(ctx))
    return Response(status_code=204)


@router.post("/machines/{machine_id}/activate")
def activate_machine(
    machine_id: int, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    with ctx.db.transaction() as conn:
        _need(conn, machine_id)
        if repo.collecting_baseline(conn) is not None:
            raise ApiError(409, "baseline_collecting", "cannot change the active machine while collecting a baseline")
        repo.set_active(conn, machine_id)
        audit.write(conn, user["id"], "machines.activate", target=str(machine_id), time_synced=_synced(ctx))
        out = repo.as_dict(conn, repo.get_row(conn, machine_id), ctx.settings.recent_window_seconds)
    ctx.services.sensor.on_machine_activated(machine_id)  # after commit: reader starts a new capture session
    return out


@router.get("/machines/{machine_id}/overview")
def overview(machine_id: int, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    from app.api.routes.device import device_info

    with ctx.db.read() as conn:
        row = _need(conn, machine_id)
        machine = repo.as_dict(conn, row, ctx.settings.recent_window_seconds)
        score = data.latest_score(conn, machine_id)
        events = data.list_events(conn, machine_id, None, None, None, None, 5)
    signal = ctx.services.sensor.latest_signal() if row["active"] else None
    return {
        "machine": machine,
        "score": score,
        # TODO: 4 stats need the axis-combination rule (contracts/features.md TBD); empty until decided.
        "stats": {},
        "latest_signal": signal,
        "latest_events": events,
        "device": device_info(ctx),
    }


# ---- features / anomaly ----


@router.get("/machines/{machine_id}/features/history", response_model=list[FeatureWindow])
def feature_history(
    machine_id: int,
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    limit: int = Query(500, ge=1, le=5000),
    ctx: AppContext = Depends(get_ctx),
) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        _need(conn, machine_id)
        return data.feature_history(conn, machine_id, _iso(from_), _iso(to), limit)


@router.get("/machines/{machine_id}/anomaly/scores", response_model=list[AnomalyScore])
def anomaly_scores(
    machine_id: int,
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    ctx: AppContext = Depends(get_ctx),
) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        _need(conn, machine_id)
        return data.scores(conn, machine_id, _iso(from_), _iso(to))


@router.get("/machines/{machine_id}/anomaly/events", response_model=list[Event])
def list_events(
    machine_id: int,
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    false_alarm: bool | None = None,
    has_raw: bool | None = None,
    limit: int = Query(100, ge=1, le=1000),
    ctx: AppContext = Depends(get_ctx),
) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        _need(conn, machine_id)
        return data.list_events(conn, machine_id, _iso(from_), _iso(to), false_alarm, has_raw, limit)


@router.get("/machines/{machine_id}/anomaly/events/{event_id}", response_model=Event)
def get_event(machine_id: int, event_id: int, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    with ctx.db.read() as conn:
        event = data.get_event(conn, machine_id, event_id)
    if event is None:
        raise ApiError(404, "not_found", "event not found")
    return event


@router.get("/machines/{machine_id}/anomaly/events/{event_id}/raw")
def event_raw(machine_id: int, event_id: int, ctx: AppContext = Depends(get_ctx)) -> Response:
    with ctx.db.read() as conn:
        event = data.get_event(conn, machine_id, event_id)
        if event is None or not event["has_raw"]:
            raise ApiError(404, "not_found", "no raw capture for this event")
    # The BLOB layout and CSV columns are TBD (openapi: "Columns TBD"); not guessed here.
    raise ApiError(501, "not_implemented", "raw export format is not defined yet")


@router.post("/machines/{machine_id}/anomaly/events/{event_id}/mark-false-alarm", status_code=204)
def mark_false_alarm(
    machine_id: int,
    event_id: int,
    user: dict[str, Any] = Depends(require_user),
    ctx: AppContext = Depends(get_ctx),
) -> Response:
    with ctx.db.transaction() as conn:
        if data.get_event(conn, machine_id, event_id) is None:
            raise ApiError(404, "not_found", "event not found")
        data.mark_false_alarm(conn, event_id)
        audit.write(
            conn, user["id"], "events.mark_false_alarm", target=f"{machine_id}/{event_id}", time_synced=_synced(ctx)
        )
    return Response(status_code=204)


# ---- baseline ----


@router.post("/machines/{machine_id}/baseline/start", status_code=202)
def baseline_start(
    machine_id: int, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    with ctx.db.transaction() as conn:
        row = _need(conn, machine_id)
        if not row["active"]:
            raise ApiError(409, "not_active", "machine must be active to collect a baseline")
        if repo.collecting_baseline(conn) is not None:
            raise ApiError(409, "baseline_collecting", "a baseline is already being collected")
        bid = repo.start_baseline(conn, machine_id, row["detector"], _synced(ctx))
        audit.write(conn, user["id"], "baseline.start", target=str(machine_id), time_synced=_synced(ctx))
    return {"baseline_id": bid, "state": "collecting"}


@router.post("/machines/{machine_id}/baseline/stop")
def baseline_stop(
    machine_id: int,
    body: BaselineStopRequest | None = None,
    user: dict[str, Any] = Depends(require_user),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, Any]:
    cancel = body.cancel if body else False
    if cancel:
        with ctx.db.transaction() as conn:
            _need(conn, machine_id)
            row = repo.collecting_baseline(conn, machine_id)
            if row is None:
                raise ApiError(409, "not_collecting", "no baseline is being collected")
            repo.cancel_baseline(conn, row["id"])
            audit.write(conn, user["id"], "baseline.cancel", target=str(machine_id), time_synced=_synced(ctx))
            return repo.baseline_status(conn, machine_id)
    # The builder may take a while, so it must not run inside the write transaction (the sensor writer would
    # wait on it). A claim in memory stops a concurrent stop from building the same baseline twice.
    with ctx.db.read() as conn:
        _need(conn, machine_id)
        row = repo.collecting_baseline(conn, machine_id)
    if row is None:
        raise ApiError(409, "not_collecting", "no baseline is being collected")
    baseline_id = int(row["id"])
    with _building_lock:
        if baseline_id in _building:
            raise ApiError(409, "not_collecting", "no baseline is being collected")
        _building.add(baseline_id)
    try:
        result = ctx.services.baseline_builder.build(baseline_id)
        if result is None:
            raise ApiError(503, "baseline_unavailable", "baseline cannot be built right now")
        with ctx.db.transaction() as conn:
            current = repo.collecting_baseline(conn, machine_id)
            if current is None or current["id"] != baseline_id:  # cancelled or finished meanwhile
                raise ApiError(409, "not_collecting", "no baseline is being collected")
            repo.finish_baseline(conn, current, result.window_count, result.params_json)
            audit.write(conn, user["id"], "baseline.stop", target=str(machine_id), time_synced=_synced(ctx))
            return repo.baseline_status(conn, machine_id)
    finally:
        with _building_lock:
            _building.discard(baseline_id)


@router.get("/machines/{machine_id}/baseline/status", response_model=BaselineStatus)
def baseline_status(machine_id: int, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    with ctx.db.read() as conn:
        _need(conn, machine_id)
        return repo.baseline_status(conn, machine_id)


# ---- detector ----


def _detector_out(ctx: AppContext, row: sqlite3.Row) -> dict[str, Any]:
    model = ctx.services.models.active_model()
    return {
        "detector": row["detector"],
        "sensitivity": row["sensitivity"],
        "consecutive_windows": row["consecutive_windows"],
        "model_name": model.model_name if model else None,
        "model_version": model.version if model else None,
    }


@router.get("/machines/{machine_id}/detector/settings", response_model=DetectorSettings)
def get_detector(machine_id: int, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    with ctx.db.read() as conn:
        return _detector_out(ctx, _need(conn, machine_id))


@router.put("/machines/{machine_id}/detector/settings", response_model=DetectorSettings)
def put_detector(
    machine_id: int,
    body: DetectorSettingsRequest,
    user: dict[str, Any] = Depends(require_user),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, Any]:
    with ctx.db.transaction() as conn:
        _need(conn, machine_id)
        repo.update_detector(conn, machine_id, body.detector, body.sensitivity, body.consecutive_windows)
        audit.write(
            conn,
            user["id"],
            "detector.update",
            target=str(machine_id),
            detail=json.dumps({"detector": body.detector, "sensitivity": body.sensitivity}),
            time_synced=_synced(ctx),
        )
        return _detector_out(ctx, repo.get_row(conn, machine_id))
