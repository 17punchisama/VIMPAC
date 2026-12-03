"""Users and sessions."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from app.core.clock import now_iso, to_iso, utcnow


def create_user(conn: sqlite3.Connection, username: str, password_hash: str, role: str = "super_admin") -> int:
    cur = conn.execute(
        "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
        (username, password_hash, role, now_iso()),
    )
    return int(cur.lastrowid)


def get_by_username(conn: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def get_by_id(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def list_users(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, username, role, created_at FROM users ORDER BY id").fetchall()


def count_users(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])


def delete_user(conn: sqlite3.Connection, user_id: int) -> bool:
    return conn.execute("DELETE FROM users WHERE id = ?", (user_id,)).rowcount > 0


def reset_failure_columns(conn: sqlite3.Connection, user_id: int) -> None:
    """Legacy columns (unused by the backoff logic); cleared by the owner `unlock` command for tidiness."""
    conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = ?", (user_id,))


def set_password_hash(conn: sqlite3.Connection, user_id: int, password_hash: str) -> None:
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id))


def rehash_password(conn: sqlite3.Connection, user_id: int, old_hash: str, new_hash: str) -> bool:
    return (
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?", (new_hash, user_id, old_hash)
        ).rowcount
        > 0
    )


def count_super_admins(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM users WHERE role = 'super_admin'").fetchone()[0])


def set_role(conn: sqlite3.Connection, user_id: int, role: str) -> None:
    conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))


def delete_user_sessions(conn: sqlite3.Connection, user_id: int) -> int:
    return conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,)).rowcount


def delete_other_sessions(conn: sqlite3.Connection, user_id: int, keep_id_hash: str) -> int:
    return conn.execute("DELETE FROM sessions WHERE user_id = ? AND id_hash != ?", (user_id, keep_id_hash)).rowcount


def create_session(conn: sqlite3.Connection, id_hash: str, user_id: int, ttl_seconds: int) -> None:
    now = utcnow()
    conn.execute(
        "INSERT INTO sessions (id_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (id_hash, user_id, to_iso(now), to_iso(now + timedelta(seconds=ttl_seconds))),
    )


def get_session_user(conn: sqlite3.Connection, id_hash: str) -> sqlite3.Row | None:
    """Return the user row for a live (unexpired) session, else None."""
    return conn.execute(
        "SELECT u.id, u.username, u.role, u.created_at FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.id_hash = ? AND s.expires_at > ?",
        (id_hash, now_iso()),
    ).fetchone()


def delete_session(conn: sqlite3.Connection, id_hash: str) -> None:
    conn.execute("DELETE FROM sessions WHERE id_hash = ?", (id_hash,))


def delete_expired_sessions(conn: sqlite3.Connection) -> int:
    return conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso(),)).rowcount
