"""Per-(username, client IP) login failure state with exponential backoff.

Stored in the existing `settings` table (key prefix `loginfail:`) so no schema change is needed and the
owner CLI (a separate process) can clear it. Keys use a hash of the username, never the raw value.

Schedule: after the Nth consecutive failure (N >= threshold) the next attempt must wait
1s, 2s, 4s, ... (2^(N-threshold)) capped at `max_delay`. Attempts that arrive during the wait are
rejected without being counted, so an attacker cannot extend the wait indefinitely.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

PREFIX = "loginfail:"
STALE_AFTER_SECONDS = 3600  # idle state older than this is dropped by the retention job


def _user_prefix(username: str) -> str:
    return PREFIX + hashlib.sha256(username.encode("utf-8")).hexdigest()[:24] + ":"


def _key(username: str, ip: str) -> str:
    return _user_prefix(username) + ip


def get(conn: sqlite3.Connection, username: str, ip: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (_key(username, ip),)).fetchone()
    return json.loads(row["value_json"]) if row else None


def put(conn: sqlite3.Connection, username: str, ip: str, state: dict[str, Any], now_epoch: float) -> None:
    state = {**state, "t": now_epoch}
    conn.execute(
        "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (_key(username, ip), json.dumps(state), str(now_epoch)),
    )


def clear(conn: sqlite3.Connection, username: str, ip: str) -> None:
    conn.execute("DELETE FROM settings WHERE key = ?", (_key(username, ip),))


def clear_user(conn: sqlite3.Connection, username: str) -> int:
    prefix = _user_prefix(username)
    return conn.execute("DELETE FROM settings WHERE substr(key, 1, ?) = ?", (len(prefix), prefix)).rowcount


def delay_for(failures: int, threshold: int, max_delay: float) -> float:
    if failures < threshold:
        return 0.0
    return float(min(2 ** (failures - threshold), max_delay))


def remaining(state: dict[str, Any] | None, now_epoch: float, max_delay: float) -> float:
    """Seconds the caller must still wait. Capped so a backwards wall-clock jump cannot extend the wait."""
    if not state:
        return 0.0
    return min(max(float(state.get("n", 0.0)) - now_epoch, 0.0), max_delay)


def purge_stale(conn: sqlite3.Connection, now_epoch: float, max_keys: int = 5_000) -> int:
    """Drop idle states, then keep at most `max_keys` states (the most recently updated ones)."""
    removed = 0
    live: list[tuple[float, str]] = []
    for row in conn.execute(
        "SELECT key, value_json FROM settings WHERE substr(key, 1, ?) = ?", (len(PREFIX), PREFIX)
    ).fetchall():
        try:
            t = float(json.loads(row["value_json"]).get("t", 0))
        except (ValueError, TypeError, AttributeError):
            t = 0.0
        if now_epoch - t > STALE_AFTER_SECONDS or t > now_epoch + STALE_AFTER_SECONDS:
            conn.execute("DELETE FROM settings WHERE key = ?", (row["key"],))
            removed += 1
        else:
            live.append((t, row["key"]))
    if len(live) > max_keys:
        live.sort()
        for _, key in live[: len(live) - max_keys]:
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
            removed += 1
    return removed
