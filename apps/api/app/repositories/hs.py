"""Stored recordings of the reference sensor (table hs_readings), paired with the main sensor's saved sessions."""

from __future__ import annotations

import sqlite3
from typing import Any

from app.core.clock import now_iso


def add(conn: sqlite3.Connection, setup: dict[str, Any], result: dict[str, Any], by: str, time_synced: bool) -> int:
    cur = conn.execute(
        "INSERT INTO hs_readings (at, time_synced, machine_id, point, duration_s, samples, mean_mms, min_mms, max_mms, "
        "out_of_range, by_user) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            now_iso(),
            int(time_synced),
            setup.get("machine_id"),
            setup.get("point") or "",
            result["duration_s"],
            result["samples"],
            result["mean_mms"],
            result["min_mms"],
            result["max_mms"],
            int(result["out_of_range"]),
            by,
        ),
    )
    return int(cur.lastrowid)


def delete(conn: sqlite3.Connection, reading_id: int) -> bool:
    return conn.execute("DELETE FROM hs_readings WHERE id = ?", (reading_id,)).rowcount > 0


def list_all(conn: sqlite3.Connection, limit: int = 200) -> list[dict[str, Any]]:
    """Newest first. `main` is the machine's latest saved session of the main sensor (any time), if there is one."""
    out: list[dict[str, Any]] = []
    for r in conn.execute("SELECT * FROM hs_readings ORDER BY at DESC, id DESC LIMIT ?", (limit,)).fetchall():
        main = None
        if r["machine_id"]:
            s = conn.execute(
                "SELECT at, rms FROM measure_sessions WHERE machine_id = ? ORDER BY at DESC, id DESC LIMIT 1",
                (r["machine_id"],),
            ).fetchone()
            if s is not None:
                main = {"at": s["at"], "rms": s["rms"]}
                main["diff_pct"] = (s["rms"] - r["mean_mms"]) / r["mean_mms"] * 100 if r["mean_mms"] > 0 else None
        out.append(
            {
                "id": r["id"],
                "at": r["at"],
                "time_synced": bool(r["time_synced"]),
                "machine_id": r["machine_id"],
                "point": r["point"],
                "duration_s": r["duration_s"],
                "samples": r["samples"],
                "mean_mms": r["mean_mms"],
                "min_mms": r["min_mms"],
                "max_mms": r["max_mms"],
                "out_of_range": bool(r["out_of_range"]),
                "by": r["by_user"],
                "main": main,
            }
        )
    return out
