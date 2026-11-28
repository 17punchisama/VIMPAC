"""Operator CLI: create the first user without any hard-coded password.

    python -m app.manage create-user <username>      (password is read from a hidden prompt)

Not exposed over HTTP. Runs against the same SQLite file as the API.
"""
from __future__ import annotations

import getpass
import sqlite3
import sys

from app.api.schemas import CreateUserRequest
from app.core.config import Settings
from app.core.security import hash_password
from app.repositories import audit
from app.repositories import users as users_repo
from app.repositories.db import Database


def create_user(db: Database, username: str, password: str) -> None:
    req = CreateUserRequest(username=username, password=password)  # same validation as the API
    with db.transaction() as conn:
        users_repo.create_user(conn, req.username, hash_password(req.password))
        audit.write(conn, None, "users.create", target=req.username, detail="via cli")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] != "create-user":
        print("usage: python -m app.manage create-user <username>", file=sys.stderr)
        return 2
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        print("passwords do not match", file=sys.stderr)
        return 1
    db = Database(Settings.from_env().db_path)
    db.migrate()
    try:
        create_user(db, args[1], password)
    except sqlite3.IntegrityError:
        print("username already exists", file=sys.stderr)
        return 1
    except ValueError:
        print("invalid username (3-32 of a-z 0-9 . _ -) or password (10-128 chars)", file=sys.stderr)
        return 1
    print("user created")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
