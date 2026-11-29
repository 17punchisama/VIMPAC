"""Operator CLI, run on the Pi only (never exposed over HTTP). Same SQLite file as the API.

    python -m app.manage create-user <username>      create a user (hidden password prompt)
    python -m app.manage unlock <username>           clear login failure/backoff state of the user
    python -m app.manage revoke-sessions <username>  end all sessions of the user
    python -m app.manage set-password <username>     new password (hidden prompt); also revokes sessions

Every command writes an audit_log row. Passwords are never logged, printed or audited.
"""

from __future__ import annotations

import getpass
import sqlite3
import sys

from pydantic import ValidationError

from app.api.schemas import CreateUserRequest
from app.core.config import Settings
from app.core.security import hash_password
from app.repositories import audit, loginguard
from app.repositories import users as users_repo
from app.repositories.db import Database

_PW_PROBE_USER = "placeholder"  # only used to run the password through the same policy as user creation


def create_user(db: Database, username: str, password: str) -> None:
    req = CreateUserRequest(username=username, password=password)  # same validation as the API
    with db.transaction() as conn:
        users_repo.create_user(conn, req.username, hash_password(req.password))
        audit.write(conn, None, "users.create", target=req.username, detail="via cli")


class UnknownUser(Exception):
    pass


def _need_user(conn: sqlite3.Connection, username: str) -> sqlite3.Row:
    row = users_repo.get_by_username(conn, username.strip().lower())
    if row is None:
        raise UnknownUser()
    return row


def unlock(db: Database, username: str) -> int:
    with db.transaction() as conn:
        user = _need_user(conn, username)
        cleared = loginguard.clear_user(conn, user["username"])
        users_repo.reset_failure_columns(conn, user["id"])
        audit.write(conn, None, "auth.unlock", target=user["username"], detail="via cli")
    return cleared


def revoke_sessions(db: Database, username: str) -> int:
    with db.transaction() as conn:
        user = _need_user(conn, username)
        n = users_repo.delete_user_sessions(conn, user["id"])
        audit.write(conn, None, "auth.revoke_sessions", target=user["username"], detail="via cli")
    return n


def set_password(db: Database, username: str, password: str) -> None:
    CreateUserRequest(username=_PW_PROBE_USER, password=password)  # password policy only
    new_hash = hash_password(password)  # computed before the write transaction
    with db.transaction() as conn:
        user = _need_user(conn, username)
        users_repo.set_password_hash(conn, user["id"], new_hash)
        users_repo.delete_user_sessions(conn, user["id"])
        audit.write(conn, None, "users.set_password", target=user["username"], detail="via cli; sessions revoked")


def _prompt_password() -> str | None:
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        print("passwords do not match", file=sys.stderr)
        return None
    return password


_USAGE = "usage: python -m app.manage {create-user|unlock|revoke-sessions|set-password} <username>"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in {"create-user", "unlock", "revoke-sessions", "set-password"}:
        print(_USAGE, file=sys.stderr)
        return 2
    cmd, username = args
    try:
        db = Database(Settings.from_env().db_path)
    except ValueError as exc:
        # Our own config errors name the variable and never echo its value; other ValueErrors (e.g. int())
        # may echo the value, so they get a generic message.
        detail = str(exc) if str(exc).startswith("VIMPAC_") else "a VIMPAC_* environment variable has an invalid value"
        print(f"invalid configuration: {detail}", file=sys.stderr)
        return 1
    db.migrate()
    try:
        if cmd == "create-user":
            password = _prompt_password()
            if password is None:
                return 1
            create_user(db, username, password)
            print("user created")
        elif cmd == "set-password":
            password = _prompt_password()
            if password is None:
                return 1
            set_password(db, username, password)
            print("password changed; sessions revoked")
        elif cmd == "unlock":
            unlock(db, username)
            print("failure state cleared")
        else:
            print(f"sessions revoked: {revoke_sessions(db, username)}")
    except sqlite3.IntegrityError:
        print("username already exists", file=sys.stderr)
        return 1
    except UnknownUser:
        print("unknown user", file=sys.stderr)
        return 1
    except (ValueError, ValidationError):
        print("invalid username (3-32 of a-z 0-9 . _ -) or password (10-128 chars)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
