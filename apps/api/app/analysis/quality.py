"""Acquisition quality metrics: effective sample rate, timing jitter, dropped samples, overflows.

Rate and jitter use the host monotonic clock stamped on each block. That clock is for diagnostics only; it
never defines sample time. Blocks are read in batches from the FIFO, so arrival times are quantised by the
polling interval: the jitter reported is an UPPER BOUND on the sensor's own sample-clock jitter, not a
measurement of it. The true sample rate vs the configured one must be confirmed on the Pi
(docs/hardware-checklist.md).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.sensor.source import SampleBlock


@dataclass(frozen=True)
class RateEstimate:
    effective_rate_hz: float
    deviation_ppm: float  # (effective - nominal) / nominal * 1e6
    jitter_rms_s: float  # rms residual of arrival time vs a straight-line fit (upper bound, see module doc)
    jitter_peak_s: float
    n_points: int


def estimate_rate(positions: np.ndarray, arrival_s: np.ndarray, nominal_hz: float) -> RateEstimate:
    """Least-squares line arrival = a + b * position (position = cumulative sample index at block end)."""
    positions = np.asarray(positions, dtype=np.float64)
    arrival_s = np.asarray(arrival_s, dtype=np.float64)
    if positions.shape != arrival_s.shape or positions.ndim != 1:
        raise ValueError("positions and arrival_s must be 1-D arrays of equal length")
    if len(positions) < 3 or np.ptp(positions) == 0:
        raise ValueError("need at least 3 blocks spanning distinct sample positions")
    slope, intercept = np.polyfit(positions, arrival_s, 1)
    residual = arrival_s - (slope * positions + intercept)
    rate = 1.0 / slope
    return RateEstimate(
        effective_rate_hz=float(rate),
        deviation_ppm=float((rate - nominal_hz) / nominal_hz * 1e6),
        jitter_rms_s=float(np.sqrt(np.mean(residual**2))),
        jitter_peak_s=float(np.max(np.abs(residual))),
        n_points=len(positions),
    )


@dataclass(frozen=True)
class QualitySnapshot:
    blocks: int
    delivered_samples: int
    lost_samples_known: int
    unknown_loss_events: int
    overflow_events: int
    session_breaks: int
    windows: int
    incomplete_windows: int
    drop_ratio: float  # known-lost / (delivered + known-lost); unknown losses are NOT in this ratio
    rate: RateEstimate | None


class QualityTracker:
    """Accumulates block/window statistics. Feed every block and every emitted window."""

    def __init__(self, nominal_rate_hz: float) -> None:
        self.nominal_rate_hz = nominal_rate_hz
        self.blocks = 0
        self.delivered = 0
        self.lost_known = 0
        self.unknown_loss_events = 0
        self.overflow_events = 0
        self.windows = 0
        self.incomplete_windows = 0
        self._positions: list[int] = []
        self._arrivals: list[float] = []
        self._session_pos = 0

    def record_block(self, block: SampleBlock) -> None:
        self.blocks += 1
        if block.overflow:
            self.overflow_events += 1
        if block.unknown_loss_before or block.overflow:
            self.unknown_loss_events += 1
            # index sequence broken: restart the rate fit so gaps do not bias it
            self._positions.clear()
            self._arrivals.clear()
            self._session_pos = 0
        self.lost_known += block.lost_before
        self.delivered += len(block)
        self._session_pos += block.lost_before + len(block)
        if block.host_monotonic_s is not None and len(block) > 0:
            self._positions.append(self._session_pos)
            self._arrivals.append(block.host_monotonic_s)

    def record_window(self, complete: bool) -> None:
        self.windows += 1
        if not complete:
            self.incomplete_windows += 1

    def snapshot(self) -> QualitySnapshot:
        total = self.delivered + self.lost_known
        rate = None
        if len(self._positions) >= 3 and self._positions[-1] != self._positions[0]:
            rate = estimate_rate(np.array(self._positions), np.array(self._arrivals), self.nominal_rate_hz)
        return QualitySnapshot(
            blocks=self.blocks,
            delivered_samples=self.delivered,
            lost_samples_known=self.lost_known,
            unknown_loss_events=self.unknown_loss_events,
            overflow_events=self.overflow_events,
            session_breaks=self.unknown_loss_events,
            windows=self.windows,
            incomplete_windows=self.incomplete_windows,
            drop_ratio=(self.lost_known / total) if total else 0.0,
            rate=rate,
        )
