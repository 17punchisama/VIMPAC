"""Machines, derived state, baselines, detector settings."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from typing import Any

from app.core.clock import now_iso, to_iso, utcnow

_ATTENTION = {"anomaly": 0, "watch": 1, "no_data": 2, "normal": 3}


def create(conn: sqlite3.Connection, name: str) -> int:
    cur = conn.execute("INSERT INTO machines (name, created_at) VALUES (?, ?)", (name, now_iso()))
    return int(cur.lastrowid)


def get_row(conn: sqlite3.Connection, machine_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM machines WHERE id = ?", (machine_id,)).fetchone()


def rename(conn: sqlite3.Connection, machine_id: int, name: str) -> None:
    conn.execute("UPDATE machines SET name = ? WHERE id = ?", (name, machine_id))


def delete(conn: sqlite3.Connection, machine_id: int) -> None:
    conn.execute("DELETE FROM machines WHERE id = ?", (machine_id,))


def get_active(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM machines WHERE active = 1").fetchone()


def set_active(conn: sqlite3.Connection, machine_id: int) -> None:
    conn.execute("UPDATE machines SET active = 0 WHERE active = 1")
    conn.execute("UPDATE machines SET active = 1 WHERE id = ?", (machine_id,))


def collecting_baseline(conn: sqlite3.Connection, machine_id: int | None = None) -> sqlite3.Row | None:
    if machine_id is None:
        return conn.execute("SELECT * FROM baselines WHERE state = 'collecting' LIMIT 1").fetchone()
    return conn.execute(
        "SELECT * FROM baselines WHERE machine_id = ? AND state = 'collecting' LIMIT 1", (machine_id,)
    ).fetchone()


def last_update(conn: sqlite3.Connection, machine_id: int) -> str | None:
    row = conn.execute(
        "SELECT MAX(wall_time) AS t FROM feature_windows WHERE machine_id = ? AND complete = 1", (machine_id,)
    ).fetchone()
    return row["t"]


def derive_state(conn: sqlite3.Connection, row: sqlite3.Row, recent_seconds: int) -> str:
    """normal / anomaly / no_data from DB facts. TODO: 'watch' needs the detector's consecutive-window
    logic (sensor-signal / ml-anomaly); it is never produced here."""
    if not row["active"]:
        return "no_data"
    cutoff = to_iso(utcnow() - timedelta(seconds=recent_seconds))
    recent = conn.execute(
        "SELECT 1 FROM feature_windows WHERE machine_id = ? AND complete = 1 AND wall_time >= ? LIMIT 1",
        (row["id"], cutoff),
    ).fetchone()
    if not recent:
        return "no_data"
    open_event = conn.execute(
        "SELECT 1 FROM events WHERE machine_id = ? AND kind = 'anomaly' AND ended_at IS NULL LIMIT 1", (row["id"],)
    ).fetchone()
    return "anomaly" if open_event else "normal"


def as_dict(conn: sqlite3.Connection, row: sqlite3.Row, recent_seconds: int) -> dict[str, Any]:
    ready = conn.execute(
        "SELECT 1 FROM baselines WHERE machine_id = ? AND state = 'ready' AND active = 1 LIMIT 1", (row["id"],)
    ).fetchone()
    return {
        "id": row["id"],
        "name": row["name"],
        "state": derive_state(conn, row, recent_seconds),
        "active": bool(row["active"]),
        "last_update": last_update(conn, row["id"]),
        "has_baseline": ready is not None,
    }


def list_all(conn: sqlite3.Connection, recent_seconds: int) -> list[dict[str, Any]]:
    items = [as_dict(conn, r, recent_seconds) for r in conn.execute("SELECT * FROM machines").fetchall()]
    items.sort(key=lambda m: (_ATTENTION[m["state"]], m["name"]))
    return items


def baseline_status(conn: sqlite3.Connection, machine_id: int) -> dict[str, Any]:
    collecting = collecting_baseline(conn, machine_id)
    if collecting:
        return {
            "state": "collecting",
            "windows_collected": collecting["windows_collected"],
            "window_count": None,
            "created_at": None,
        }
    ready = conn.execute(
        "SELECT * FROM baselines WHERE machine_id = ? AND state = 'ready' AND active = 1 ORDER BY id DESC LIMIT 1",
        (machine_id,),
    ).fetchone()
    if ready:
        return {
            "state": "ready",
            "windows_collected": ready["windows_collected"],
            "window_count": ready["window_count"],
            "created_at": ready["created_at"],
        }
    return {"state": "idle", "windows_collected": 0, "window_count": None, "created_at": None}


def start_baseline(conn: sqlite3.Connection, machine_id: int, detector: str, time_synced: bool) -> int:
    cur = conn.execute(
        "INSERT INTO baselines (machine_id, detector, state, created_at, time_synced) "
        "VALUES (?, ?, 'collecting', ?, ?)",
        (machine_id, detector, now_iso(), int(time_synced)),
    )
    return int(cur.lastrowid)


def cancel_baseline(conn: sqlite3.Connection, baseline_id: int) -> None:
    conn.execute("UPDATE baselines SET state = 'cancelled' WHERE id = ?", (baseline_id,))


def finish_baseline(conn: sqlite3.Connection, row: sqlite3.Row, window_count: int, params_json: str) -> None:
    conn.execute(
        "UPDATE baselines SET active = 0 WHERE machine_id = ? AND detector = ?", (row["machine_id"], row["detector"])
    )
    conn.execute(
        "UPDATE baselines SET state = 'ready', active = 1, window_count = ?, params_json = ? WHERE id = ?",
        (window_count, params_json, row["id"]),
    )


def update_detector(
    conn: sqlite3.Connection, machine_id: int, detector: str, sensitivity: str, consecutive_windows: int | None
) -> None:
    conn.execute(
        "UPDATE machines SET detector = ?, sensitivity = ?, consecutive_windows = ? WHERE id = ?",
        (detector, sensitivity, consecutive_windows, machine_id),
    )
