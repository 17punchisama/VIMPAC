"""Sample time = sample index / sample rate. The system clock is never read in this package.

The Pi has no RTC, so absolute time is only available if the caller supplies an epoch for the session start
(for example after NTP sync) and says so with ``time_synced=True``. Otherwise only session-relative time exists
and consumers must treat the data as "time not synced".
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SessionClock:
    time_synced: bool = False
    epoch_utc_s: float | None = None  # UTC seconds at sample index 0 of the session; supplied by caller

    def __post_init__(self) -> None:
        if self.time_synced and self.epoch_utc_s is None:
            raise ValueError("time_synced=True requires epoch_utc_s")
        if not self.time_synced and self.epoch_utc_s is not None:
            raise ValueError("epoch_utc_s given but time_synced=False")


def relative_time_s(sample_index: int, sample_rate_hz: float) -> float:
    return sample_index / sample_rate_hz


def absolute_time_s(clock: SessionClock, sample_index: int, sample_rate_hz: float) -> float | None:
    """UTC seconds of a sample, or None when the session time is not synced."""
    if not clock.time_synced or clock.epoch_utc_s is None:
        return None
    return clock.epoch_utc_s + sample_index / sample_rate_hz
