"""Machines and sessions of the Measure screens (tables measure_machines, measure_sessions)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any

from app.core.clock import now_iso


def upsert_machine(conn: sqlite3.Connection, m: dict[str, Any]) -> bool:
    """Insert or update by id. Returns True when the row is new."""
    exists = conn.execute("SELECT 1 FROM measure_machines WHERE id = ?", (m["id"],)).fetchone() is not None
    if exists:
        conn.execute(
            "UPDATE measure_machines SET name=?, kw=?, base=?, rpm=?, supply_hz=?, custom_limit=? WHERE id=?",
            (m["name"], m["kw"], m["base"], m["rpm"], m["supply_hz"], m["custom_limit"], m["id"]),
        )
    else:
        conn.execute(
            "INSERT INTO measure_machines (id, name, kw, base, rpm, supply_hz, custom_limit, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (m["id"], m["name"], m["kw"], m["base"], m["rpm"], m["supply_hz"], m["custom_limit"], now_iso()),
        )
    return not exists


def machine_exists(conn: sqlite3.Connection, machine_id: str) -> bool:
    return conn.execute("SELECT 1 FROM measure_machines WHERE id = ?", (machine_id,)).fetchone() is not None


def add_session(conn: sqlite3.Connection, s: dict[str, Any], by: str, time_synced: bool) -> int:
    pred = {"cnn": s.get("cnn"), "xgb": s.get("xgb")}
    cur = conn.execute(
        "INSERT INTO measure_sessions (machine_id, at, time_synced, duration_s, rms, prediction_json, by_user) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            s["machine_id"],
            s["at"],
            int(time_synced),
            s["duration_s"],
            s["rms"],
            json.dumps(pred) if pred["cnn"] or pred["xgb"] else None,
            by,
        ),
    )
    return int(cur.lastrowid)


DEVICE_TZ = timezone(timedelta(hours=7))  # the dashboard shows device-local time (Thailand)


def _parse_at(at: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def delete_day(conn: sqlite3.Connection, machine_id: str, day: date, only_by: str | None = None) -> tuple[int, int]:
    """Delete the machine's sessions whose time falls on `day` in UTC+7 -> (deleted, kept).

    only_by: delete only the sessions saved by this user; the other sessions of the day are kept and counted.
    Times are compared after parsing, not as strings: `at` comes from the browser and may differ in format.
    """
    start = datetime.combine(day, time(), DEVICE_TZ)
    end = start + timedelta(days=1)
    rows = [
        r
        for r in conn.execute("SELECT id, at, by_user FROM measure_sessions WHERE machine_id = ?", (machine_id,))
        if (t := _parse_at(r["at"])) is not None and start <= t < end
    ]
    ids = [r["id"] for r in rows if only_by is None or r["by_user"] == only_by]
    conn.executemany("DELETE FROM measure_sessions WHERE id = ?", [(i,) for i in ids])
    return len(ids), len(rows) - len(ids)


def history(conn: sqlite3.Connection, per_machine: int = 200) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in conn.execute("SELECT * FROM measure_machines ORDER BY created_at, id").fetchall():
        sessions = []
        rows = conn.execute(
            "SELECT * FROM measure_sessions WHERE machine_id = ? ORDER BY at DESC, id DESC LIMIT ?",
            (m["id"], per_machine),
        ).fetchall()
        for r in reversed(rows):
            pred = json.loads(r["prediction_json"]) if r["prediction_json"] else {}
            sessions.append(
                {
                    "machine_id": r["machine_id"],
                    "at": r["at"],
                    "time_synced": bool(r["time_synced"]),
                    "duration_s": r["duration_s"],
                    "rms": r["rms"],
                    "cnn": pred.get("cnn"),
                    "xgb": pred.get("xgb"),
                    "by": r["by_user"],
                }
            )
        out.append(
            {
                "machine": {
                    "id": m["id"],
                    "name": m["name"],
                    "kw": m["kw"],
                    "base": m["base"],
                    "rpm": m["rpm"],
                    "supply_hz": m["supply_hz"],
                    "custom_limit": m["custom_limit"],
                },
                "sessions": sessions,
            }
        )
    return out
