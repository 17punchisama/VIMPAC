"""Users and sessions."""
from __future__ import annotations

import sqlite3
from datetime import timedelta

from app.core.clock import now_iso, to_iso, utcnow


def create_user(conn: sqlite3.Connection, username: str, password_hash: str) -> int:
    cur = conn.execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
        (username, password_hash, now_iso()),
    )
    return int(cur.lastrowid)


def get_by_username(conn: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def get_by_id(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def list_users(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, username, created_at FROM users ORDER BY id").fetchall()


def count_users(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])


def delete_user(conn: sqlite3.Connection, user_id: int) -> bool:
    return conn.execute("DELETE FROM users WHERE id = ?", (user_id,)).rowcount > 0


def is_locked(row: sqlite3.Row) -> bool:
    return bool(row["locked_until"]) and row["locked_until"] > now_iso()


def record_failure(conn: sqlite3.Connection, user_id: int, max_failures: int, lockout_seconds: int) -> bool:
    """Count a failed login. Returns True when this failure triggered a lockout."""
    row = conn.execute("SELECT failed_logins FROM users WHERE id = ?", (user_id,)).fetchone()
    failures = int(row["failed_logins"]) + 1
    if failures >= max_failures:
        locked_until = to_iso(utcnow() + timedelta(seconds=lockout_seconds))
        conn.execute("UPDATE users SET failed_logins = 0, locked_until = ? WHERE id = ?", (locked_until, user_id))
        return True
    conn.execute("UPDATE users SET failed_logins = ? WHERE id = ?", (failures, user_id))
    return False


def record_success(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = ?", (user_id,))


def create_session(conn: sqlite3.Connection, id_hash: str, user_id: int, ttl_seconds: int) -> None:
    now = utcnow()
    conn.execute(
        "INSERT INTO sessions (id_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (id_hash, user_id, to_iso(now), to_iso(now + timedelta(seconds=ttl_seconds))),
    )


def get_session_user(conn: sqlite3.Connection, id_hash: str) -> sqlite3.Row | None:
    """Return the user row for a live (unexpired) session, else None."""
    return conn.execute(
        "SELECT u.id, u.username, u.created_at FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.id_hash = ? AND s.expires_at > ?",
        (id_hash, now_iso()),
    ).fetchone()


def delete_session(conn: sqlite3.Connection, id_hash: str) -> None:
    conn.execute("DELETE FROM sessions WHERE id_hash = ?", (id_hash,))


def delete_expired_sessions(conn: sqlite3.Connection) -> int:
    return conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso(),)).rowcount
