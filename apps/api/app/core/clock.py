"""Time helpers. The Pi has no RTC: wall-clock values are best-effort and flagged by time_synced."""
from __future__ import annotations

from datetime import datetime, timezone

# Fixed-width UTC format so lexicographic order equals chronological order in SQLite TEXT columns.
_FMT = "%Y-%m-%dT%H:%M:%S.%fZ"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime(_FMT)


def from_iso(value: str) -> datetime:
    return datetime.strptime(value, _FMT).replace(tzinfo=timezone.utc)


def now_iso() -> str:
    return to_iso(utcnow())
