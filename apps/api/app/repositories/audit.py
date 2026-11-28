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
) -> None:
    conn.execute(
        "INSERT INTO audit_log (at, time_synced, user_id, action, target, detail) VALUES (?, ?, ?, ?, ?, ?)",
        (now_iso(), int(time_synced), user_id, action, target, detail),
    )
