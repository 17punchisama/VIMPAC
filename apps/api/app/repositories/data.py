"""Feature windows, scores, events, raw captures, settings and retention."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import timedelta
from typing import Any

from app.core.clock import now_iso, to_iso, utcnow


def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value_json"]) if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (key, json.dumps(value), now_iso()),
    )


def _range_clause(column: str, start: str | None, end: str | None, params: list[Any]) -> str:
    sql = ""
    if start:
        sql += f" AND {column} >= ?"
        params.append(start)
    if end:
        sql += f" AND {column} <= ?"
        params.append(end)
    return sql


def feature_history(
    conn: sqlite3.Connection, machine_id: int, start: str | None, end: str | None, limit: int
) -> list[dict[str, Any]]:
    params: list[Any] = [machine_id]
    sql = (
        "SELECT window_index, wall_time, time_synced, features_json FROM feature_windows "
        "WHERE machine_id = ? AND complete = 1"
        + _range_clause("wall_time", start, end, params)
        + " ORDER BY wall_time DESC, id DESC LIMIT ?"
    )
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [
        {
            "window_index": r["window_index"],
            "time": r["wall_time"],
            "time_synced": bool(r["time_synced"]),
            "features": json.loads(r["features_json"]),
        }
        for r in reversed(rows)
    ]


def scores(
    conn: sqlite3.Connection, machine_id: int, start: str | None, end: str | None, limit: int = 5000
) -> list[dict[str, Any]]:
    params: list[Any] = [machine_id]
    sql = (
        "SELECT w.window_index, w.wall_time, s.detector, s.score, s.threshold FROM anomaly_scores s "
        "JOIN feature_windows w ON w.id = s.window_id WHERE w.machine_id = ? AND w.complete = 1"
        + _range_clause("w.wall_time", start, end, params)
        + " ORDER BY w.wall_time DESC, s.id DESC LIMIT ?"
    )
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [
        {
            "window_index": r["window_index"],
            "time": r["wall_time"],
            "detector": r["detector"],
            "score": r["score"],
            "threshold": r["threshold"],
        }
        for r in reversed(rows)
    ]


def latest_score(conn: sqlite3.Connection, machine_id: int) -> dict[str, Any] | None:
    items = scores(conn, machine_id, None, None, limit=1)
    return items[0] if items else None


_EVENT_SELECT = "SELECT e.*, EXISTS(SELECT 1 FROM raw_captures r WHERE r.event_id = e.id) AS has_raw FROM events e"


def _event(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": r["id"],
        "started_at": r["started_at"],
        "ended_at": r["ended_at"],
        "machine_id": r["machine_id"],
        "kind": r["kind"],
        "time_synced": bool(r["time_synced"]),
        "peak_score": r["peak_score"],
        "false_alarm": bool(r["false_alarm"]),
        "has_raw": bool(r["has_raw"]),
        "detector": r["detector"],
        "sensitivity": r["sensitivity"],
    }


def list_events(
    conn: sqlite3.Connection,
    machine_id: int,
    start: str | None,
    end: str | None,
    false_alarm: bool | None,
    has_raw: bool | None,
    limit: int,
) -> list[dict[str, Any]]:
    params: list[Any] = [machine_id]
    sql = _EVENT_SELECT + " WHERE e.machine_id = ?" + _range_clause("e.started_at", start, end, params)
    if false_alarm is not None:
        sql += " AND e.false_alarm = ?"
        params.append(int(false_alarm))
    if has_raw is not None:
        sql += " AND EXISTS(SELECT 1 FROM raw_captures r WHERE r.event_id = e.id) = ?"
        params.append(int(has_raw))
    sql += " ORDER BY e.started_at DESC, e.id DESC LIMIT ?"
    params.append(limit)
    return [_event(r) for r in conn.execute(sql, params).fetchall()]


def get_event(conn: sqlite3.Connection, machine_id: int, event_id: int) -> dict[str, Any] | None:
    r = conn.execute(_EVENT_SELECT + " WHERE e.machine_id = ? AND e.id = ?", (machine_id, event_id)).fetchone()
    return _event(r) if r else None


def mark_false_alarm(conn: sqlite3.Connection, event_id: int) -> None:
    conn.execute("UPDATE events SET false_alarm = 1 WHERE id = ?", (event_id,))


def has_raw_capture(conn: sqlite3.Connection, event_id: int) -> bool:
    return conn.execute("SELECT 1 FROM raw_captures WHERE event_id = ? LIMIT 1", (event_id,)).fetchone() is not None


def run_retention(conn: sqlite3.Connection, retention_days: int, raw_max_count: int) -> dict[str, int]:
    """Delete old data. Users, settings, baselines, thresholds and audit_log are never deleted here.
    Must run inside a transaction."""
    cutoff = to_iso(utcnow() - timedelta(days=retention_days))
    deleted: dict[str, int] = {}
    # Order matters: scores reference windows; raw captures reference events.
    deleted["raw_captures"] = conn.execute(
        "DELETE FROM raw_captures WHERE created_at < ? OR id IN ("
        "SELECT id FROM raw_captures ORDER BY id DESC LIMIT -1 OFFSET ?)",
        (cutoff, raw_max_count),
    ).rowcount
    deleted["events"] = conn.execute(
        "DELETE FROM events WHERE started_at < ? AND ended_at IS NOT NULL", (cutoff,)
    ).rowcount
    deleted["feature_windows"] = conn.execute(
        "DELETE FROM feature_windows WHERE wall_time IS NOT NULL AND wall_time < ?", (cutoff,)
    ).rowcount  # anomaly_scores go with them (ON DELETE CASCADE)
    deleted["capture_sessions"] = conn.execute(
        "DELETE FROM capture_sessions WHERE ended_at IS NOT NULL AND ended_at < ? "
        "AND NOT EXISTS (SELECT 1 FROM feature_windows w WHERE w.session_id = capture_sessions.id) "
        "AND NOT EXISTS (SELECT 1 FROM raw_captures r WHERE r.start_session_id = capture_sessions.id)",
        (cutoff,),
    ).rowcount
    from app.repositories import loginguard

    deleted["login_failures"] = loginguard.purge_stale(conn, time.time())
    deleted["sessions"] = conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso(),)).rowcount
    return deleted
