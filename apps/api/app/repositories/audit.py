"""audit_log writer. Callers pass only identifiers/enums in `detail`, never passwords, tokens or Wi-Fi keys."""

from __future__ import annotations

import sqlite3

from app.core.clock import now_iso


def write(
    conn: sqlite3.Connection,
    user_id: int | None,
    action: str,
    target: str | None = None,
    detail: str | None = None,
    time_synced: bool = False,
) -> int:
    cur = conn.execute(
        "INSERT INTO audit_log (at, time_synced, user_id, action, target, detail) VALUES (?, ?, ?, ?, ?, ?)",
        (now_iso(), int(time_synced), user_id, action, target, detail),
    )
    return int(cur.lastrowid)


def recent(conn: sqlite3.Connection, limit: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT a.id, a.at, a.time_synced, u.username, a.action, a.target, a.detail "
        "FROM audit_log a LEFT JOIN users u ON u.id = a.user_id ORDER BY a.id DESC LIMIT ?",
        (limit,),
    ).fetchall()


def update_detail(conn: sqlite3.Connection, audit_id: int, detail: str) -> bool:
    return conn.execute("UPDATE audit_log SET detail = ? WHERE id = ?", (detail, audit_id)).rowcount > 0
