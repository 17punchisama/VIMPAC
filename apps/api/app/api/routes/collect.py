"""Training-data recorder endpoints (contracts/openapi.yaml, tag collect). Every endpoint needs a session."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, BinaryIO

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse, StreamingResponse

from app.api.deps import AppContext, get_ctx, require_admin, require_user
from app.api.schemas import CollectRequest
from app.collect.manager import CollectBusy, CollectManager, CollectState, StorageLow
from app.collect.preview import build_preview
from app.core.errors import ApiError
from app.repositories import audit

router = APIRouter(tags=["collect"], dependencies=[Depends(require_admin)])


def _mgr(ctx: AppContext) -> CollectManager:
    return ctx.services.collect  # type: ignore[no-any-return]


def _audit(ctx: AppContext, user: dict[str, Any], action: str, target: str | None = None) -> None:
    with ctx.db.transaction() as conn:
        audit.write(conn, user["id"], action, target=target, time_synced=ctx.services.clock.time_synced())


@router.get("/collect/status")
def collect_status(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _mgr(ctx).status()


@router.post("/collect", status_code=202)
def collect_start(
    body: CollectRequest, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    _audit(ctx, user, "collect.start", target=body.label)
    try:
        return _mgr(ctx).start(body.label, body.duration_s, body.filename, body.machine)
    except CollectBusy:
        raise ApiError(409, "collect_busy", "a recording is already running") from None
    except StorageLow:
        raise ApiError(507, "insufficient_storage", "not enough free storage") from None


@router.post("/collect/record", status_code=202)
def collect_record(user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    try:
        out = _mgr(ctx).record()
    except CollectState:
        raise ApiError(409, "collect_state", "not waiting for the record command") from None
    _audit(ctx, user, "collect.record")
    return out


@router.post("/collect/cancel")
def collect_cancel(user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    try:
        out = _mgr(ctx).cancel()
    except CollectState:
        raise ApiError(409, "collect_state", "no recording is running") from None
    _audit(ctx, user, "collect.cancel")
    return out


@router.get("/collect/recordings")
def collect_recordings(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _mgr(ctx).recordings()


@router.get("/collect/files/{name}")
def collect_file(
    name: str, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> FileResponse:
    path = _mgr(ctx).file_path(name)
    if path is None:
        raise ApiError(404, "not_found", "file not found")
    _audit(ctx, user, "collect.download", target=path.name)
    return FileResponse(path, media_type="text/csv", filename=path.name)


@router.get("/collect/files/{name}/recordings/{sample_id}/preview")
def collect_preview(name: str, sample_id: int, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    mgr = _mgr(ctx)
    path = mgr.file_path(name)
    out = build_preview(path, sample_id) if path is not None and mgr.has_recording(name, sample_id) else None
    if out is None:
        raise ApiError(404, "not_found", "recording not found")
    return out


@router.delete("/collect/files/{name}/recordings/{sample_id}", status_code=204)
def collect_delete(
    name: str, sample_id: int, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> Response:
    try:
        deleted = _mgr(ctx).delete_recording(name, sample_id)
    except CollectBusy:
        raise ApiError(409, "collect_busy", "a recording is running; delete after it finishes") from None
    if not deleted:
        raise ApiError(404, "not_found", "recording not found")
    _audit(ctx, user, "collect.delete", target=f"{name}#{sample_id}")
    return Response(status_code=204)


def _chunks(fh: BinaryIO) -> Iterator[bytes]:
    try:
        while chunk := fh.read(1024 * 256):
            yield chunk
    finally:
        fh.close()


@router.get("/collect/archive.zip")
def collect_archive(
    user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> StreamingResponse:
    _audit(ctx, user, "collect.download", target="archive")
    return StreamingResponse(
        _chunks(_mgr(ctx).archive()),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="vimpac-training-data.zip"'},
    )
