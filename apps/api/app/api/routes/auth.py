"""Login, logout, current user, user management."""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse

from app.api.deps import COOKIE_NAME, AppContext, client_ip, get_ctx, require_admin, require_user
from app.api.schemas import (
    AuditEntry,
    ChangePasswordRequest,
    CreateUserRequest,
    LoginRequest,
    ResetPasswordRequest,
    SetRoleRequest,
    User,
)
from app.core.errors import ApiError
from app.core.security import (
    DUMMY_HASH,
    HashingBusy,
    hash_password,
    hash_session_id,
    needs_rehash,
    new_session_id,
    verify_password,
)
from app.repositories import audit, loginguard
from app.repositories import users as users_repo

public = APIRouter(tags=["auth"])
protected = APIRouter(dependencies=[Depends(require_user)])


def _user_out(row: Any) -> dict[str, Any]:
    return {"id": row["id"], "username": row["username"], "role": row["role"], "created_at": row["created_at"]}


@public.post("/auth/login", response_model=User)
def login(body: LoginRequest, request: Request, ctx: AppContext = Depends(get_ctx)) -> Response:
    if not ctx.login_limiter.allow(client_ip(request)):
        return JSONResponse(
            {"code": "rate_limited", "message": "too many attempts, try again later"},
            status_code=429,
            headers={"Retry-After": str(ctx.settings.login_rate_window_seconds)},
        )
    s = ctx.settings
    ip = client_ip(request)
    now = ctx.clock()
    # 1) read state (no write transaction is held while the password hash is computed)
    with ctx.db.read() as conn:
        row = users_repo.get_by_username(conn, body.username)
        state = loginguard.get(conn, body.username, ip)
    waiting = loginguard.remaining(state, now, s.login_backoff_max_seconds) > 0
    # 2) always exactly one hash verification, so timing does not reveal unknown users or a wait in force
    ok = verify_password(body.password, row["password_hash"] if row is not None and not waiting else DUMMY_HASH)
    success = row is not None and not waiting and ok
    # 3) short write transaction
    sid = ""
    out: dict[str, Any] = {}
    new_hash = None
    if success and needs_rehash(row["password_hash"]):
        with contextlib.suppress(HashingBusy):  # upgrade on a later login; this login already succeeded
            new_hash = hash_password(body.password)
    if success:
        try:
            with ctx.db.transaction() as conn:
                # Epoch check: the password was verified against row["password_hash"]. Every password change
                # (owner set-password) stores a fresh salted hash, so if the stored hash is no longer the one
                # that was verified, the credentials are outdated and no session may be created. Writers are
                # serialised (BEGIN IMMEDIATE), so either this commit lands first (set-password then deletes the
                # session) or set-password lands first (and this login is refused here).
                current = conn.execute("SELECT password_hash FROM users WHERE id = ?", (row["id"],)).fetchone()
                if current is None or current["password_hash"] != row["password_hash"]:
                    success = False
                else:
                    loginguard.clear(conn, body.username, ip)
                    if new_hash is not None:  # upgrade legacy/outdated hash (the check above proved it unchanged)
                        users_repo.rehash_password(conn, row["id"], row["password_hash"], new_hash)
                    sid = new_session_id()
                    users_repo.create_session(conn, hash_session_id(sid), row["id"], s.session_ttl_seconds)
                    audit.write(conn, row["id"], "auth.login", target=row["username"], time_synced=_synced(ctx))
                    out = _user_out(row)
        except sqlite3.IntegrityError:  # user deleted between the read and the write
            success = False
    elif not waiting:
        # Attempts made during a wait are rejected without being counted (the wait cannot be extended).
        with ctx.db.transaction() as conn:
            _record_failure(ctx, conn, body.username, ip, row, now)
    if not success:
        # Same body for wrong password, unknown user and an attempt made during the wait (no enumeration).
        raise ApiError(401, "invalid_credentials", "invalid username or password")
    resp = JSONResponse(out)
    # ADR 0004: HttpOnly + SameSite=Strict; Secure on by default (env switch for local http development only).
    resp.set_cookie(
        COOKIE_NAME,
        sid,
        max_age=s.session_ttl_seconds,
        httponly=True,
        samesite="strict",
        secure=s.cookie_secure,
        path="/",
    )
    return resp


_AUDIT_WINDOW_SECONDS = 300


def _record_failure(ctx: AppContext, conn: sqlite3.Connection, username: str, ip: str, row: Any, now: float) -> None:
    s = ctx.settings
    state = loginguard.get(conn, username, ip) or {"c": 0}
    failures = int(state.get("c", 0)) + 1
    state["c"] = failures
    state["n"] = now + loginguard.delay_for(failures, s.login_max_failures, s.login_backoff_max_seconds)
    # Audit failed logins without the password. Repeated failures of one (username, IP) within a window update
    # a single audit row instead of adding rows, so the table cannot be flooded.
    safe_name = re.sub(r"[^a-z0-9._-]", "?", username)[:64]
    detail_count = int(state.get("ac", 0)) + 1
    in_window = state.get("ar") is not None and now - float(state.get("aw", 0)) < _AUDIT_WINDOW_SECONDS
    detail = json.dumps({"failures_in_window": detail_count if in_window else 1})
    if in_window and audit.update_detail(conn, state["ar"], detail):
        state["ac"] = detail_count
    else:
        state["ar"] = audit.write(
            conn,
            row["id"] if row is not None else None,
            "auth.login_failed",
            target=safe_name,
            detail=detail,
            time_synced=_synced(ctx),
        )
        state["aw"], state["ac"] = now, 1
    loginguard.put(conn, username, ip, state, now)


def _synced(ctx: AppContext) -> bool:
    return ctx.services.clock.time_synced()


@protected.post("/auth/logout", status_code=204)
def logout(request: Request, ctx: AppContext = Depends(get_ctx)) -> Response:
    sid = request.cookies.get(COOKIE_NAME)
    if sid:
        with ctx.db.transaction() as conn:
            users_repo.delete_session(conn, hash_session_id(sid))
    resp = Response(status_code=204)
    resp.delete_cookie(COOKIE_NAME, path="/")
    return resp


@protected.get("/auth/me", response_model=User)
def me(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    return user


@protected.put("/auth/password", status_code=204)
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_user),
    ctx: AppContext = Depends(get_ctx),
) -> Response:
    # Shares the login limiter: a stolen session must not allow fast guessing of the current password.
    if not ctx.login_limiter.allow(client_ip(request)):
        return JSONResponse(
            {"code": "rate_limited", "message": "too many attempts, try again later"},
            status_code=429,
            headers={"Retry-After": str(ctx.settings.login_rate_window_seconds)},
        )
    with ctx.db.read() as conn:
        row = users_repo.get_by_id(conn, user["id"])
    old_hash = row["password_hash"] if row is not None else DUMMY_HASH
    if not verify_password(body.current_password, old_hash):
        raise ApiError(403, "wrong_password", "current password is wrong")
    new_hash = hash_password(body.new_password)  # computed before the write transaction
    keep = hash_session_id(request.cookies.get(COOKIE_NAME, ""))
    with ctx.db.transaction() as conn:
        # Compare-and-swap: refused if the password was changed meanwhile (e.g. reset by an admin).
        if not users_repo.rehash_password(conn, user["id"], old_hash, new_hash):
            raise ApiError(409, "conflict", "the password changed meanwhile")
        users_repo.delete_other_sessions(conn, user["id"], keep)
        audit.write(conn, user["id"], "auth.change_password", target=user["username"], time_synced=_synced(ctx))
    return Response(status_code=204)


# ---- user management (super_admin only) ----


def _need_other_user(conn: sqlite3.Connection, actor: dict[str, Any], user_id: int) -> sqlite3.Row:
    """The target of an admin action. Checked inside the write transaction, so two admins acting on each other at
    the same time cannot leave the device without a super_admin."""
    current = users_repo.get_by_id(conn, actor["id"])
    if current is None or current["role"] != "super_admin":
        raise ApiError(403, "forbidden", "super_admin role required")
    target = users_repo.get_by_id(conn, user_id)
    if target is None:
        raise ApiError(404, "not_found", "user not found")
    return target


@protected.get("/users", response_model=list[User])
def list_users(_: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        return [_user_out(r) for r in users_repo.list_users(conn)]


@protected.post("/users", status_code=201, response_model=User)
def create_user(
    body: CreateUserRequest, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    pw_hash = hash_password(body.password)
    try:
        with ctx.db.transaction() as conn:
            uid = users_repo.create_user(conn, body.username, pw_hash, role=body.role)
            audit.write(
                conn,
                user["id"],
                "users.create",
                target=body.username,
                detail=f"role={body.role}",
                time_synced=_synced(ctx),
            )
            return _user_out(users_repo.get_by_id(conn, uid))
    except sqlite3.IntegrityError:
        raise ApiError(409, "conflict", "username already exists") from None


@protected.put("/users/{user_id}/role", response_model=User)
def set_role(
    user_id: int,
    body: SetRoleRequest,
    user: dict[str, Any] = Depends(require_admin),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, Any]:
    with ctx.db.transaction() as conn:
        target = _need_other_user(conn, user, user_id)
        if target["id"] == user["id"]:
            raise ApiError(409, "own_account", "you cannot change your own role")
        users_repo.set_role(conn, user_id, body.role)
        audit.write(
            conn,
            user["id"],
            "users.set_role",
            target=target["username"],
            detail=f"role={body.role}",
            time_synced=_synced(ctx),
        )
        return _user_out(users_repo.get_by_id(conn, user_id))


@protected.put("/users/{user_id}/password", status_code=204)
def reset_password(
    user_id: int,
    body: ResetPasswordRequest,
    user: dict[str, Any] = Depends(require_admin),
    ctx: AppContext = Depends(get_ctx),
) -> Response:
    new_hash = hash_password(body.password)
    with ctx.db.transaction() as conn:
        target = _need_other_user(conn, user, user_id)
        if target["id"] == user["id"]:
            raise ApiError(409, "own_account", "change your own password with your current password")
        users_repo.set_password_hash(conn, user_id, new_hash)
        users_repo.delete_user_sessions(conn, user_id)
        loginguard.clear_user(conn, target["username"])
        audit.write(conn, user["id"], "users.set_password", target=target["username"], time_synced=_synced(ctx))
    return Response(status_code=204)


@protected.delete("/users/{user_id}", status_code=204)
def delete_user(
    user_id: int, user: dict[str, Any] = Depends(require_admin), ctx: AppContext = Depends(get_ctx)
) -> Response:
    with ctx.db.transaction() as conn:
        target = _need_other_user(conn, user, user_id)
        if users_repo.count_users(conn) <= 1:
            raise ApiError(409, "last_user", "cannot delete the last remaining user")
        if target["id"] == user["id"]:
            raise ApiError(409, "own_account", "you cannot delete your own account")
        users_repo.delete_user(conn, user_id)  # sessions are removed by ON DELETE CASCADE
        loginguard.clear_user(conn, target["username"])
        audit.write(conn, user["id"], "users.delete", target=target["username"], time_synced=_synced(ctx))
    return Response(status_code=204)


@protected.get("/audit", response_model=list[AuditEntry])
def audit_log(
    limit: int = Query(50, ge=1, le=200),
    _: dict[str, Any] = Depends(require_admin),
    ctx: AppContext = Depends(get_ctx),
) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        return [dict(r) for r in audit.recent(conn, limit)]
