"""Login, logout, current user, user management."""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.api.deps import COOKIE_NAME, AppContext, client_ip, get_ctx, require_user
from app.api.schemas import CreateUserRequest, LoginRequest, User
from app.core.errors import ApiError
from app.core.security import DUMMY_HASH, hash_password, hash_session_id, new_session_id, verify_password
from app.repositories import audit
from app.repositories import users as users_repo

public = APIRouter(tags=["auth"])
protected = APIRouter(dependencies=[Depends(require_user)])

def _user_out(row: Any) -> dict[str, Any]:
    return {"id": row["id"], "username": row["username"], "created_at": row["created_at"]}


@public.post("/auth/login", response_model=User)
def login(body: LoginRequest, request: Request, ctx: AppContext = Depends(get_ctx)) -> Response:
    if not ctx.login_limiter.allow(client_ip(request)):
        return JSONResponse(
            {"code": "rate_limited", "message": "too many attempts, try again later"},
            status_code=429,
            headers={"Retry-After": str(ctx.settings.login_rate_window_seconds)},
        )
    s = ctx.settings
    with ctx.db.transaction() as conn:
        row = users_repo.get_by_username(conn, body.username)
        locked = row is not None and users_repo.is_locked(row)
        # Always run one hash verification so timing does not reveal unknown or locked accounts.
        ok = verify_password(body.password, row["password_hash"] if row is not None and not locked else DUMMY_HASH)
        failed = row is None or locked or not ok
        if failed:
            # A locked account answers like a wrong password (no account enumeration).
            if row is not None and not locked:
                if users_repo.record_failure(conn, row["id"], s.login_max_failures, s.login_lockout_seconds):
                    audit.write(conn, row["id"], "auth.lockout", target=row["username"], time_synced=_synced(ctx))
        else:
            users_repo.record_success(conn, row["id"])
            sid = new_session_id()
            users_repo.create_session(conn, hash_session_id(sid), row["id"], s.session_ttl_seconds)
            audit.write(conn, row["id"], "auth.login", target=row["username"], time_synced=_synced(ctx))
            out = _user_out(row)
    if failed:
        # Raised after the transaction so the failure counter is committed, not rolled back.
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


@protected.get("/users", response_model=list[User])
def list_users(ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    with ctx.db.read() as conn:
        return [_user_out(r) for r in users_repo.list_users(conn)]


@protected.post("/users", status_code=201, response_model=User)
def create_user(
    body: CreateUserRequest, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    pw_hash = hash_password(body.password)
    try:
        with ctx.db.transaction() as conn:
            uid = users_repo.create_user(conn, body.username, pw_hash)
            audit.write(conn, user["id"], "users.create", target=body.username, time_synced=_synced(ctx))
            return _user_out(users_repo.get_by_id(conn, uid))
    except sqlite3.IntegrityError:
        raise ApiError(409, "conflict", "username already exists") from None


@protected.delete("/users/{user_id}", status_code=204)
def delete_user(
    user_id: int, user: dict[str, Any] = Depends(require_user), ctx: AppContext = Depends(get_ctx)
) -> Response:
    with ctx.db.transaction() as conn:
        target = users_repo.get_by_id(conn, user_id)
        if target is None:
            raise ApiError(404, "not_found", "user not found")
        if users_repo.count_users(conn) <= 1:
            raise ApiError(409, "last_user", "cannot delete the last remaining user")
        users_repo.delete_user(conn, user_id)
        audit.write(conn, user["id"], "users.delete", target=target["username"], time_synced=_synced(ctx))
    return Response(status_code=204)
