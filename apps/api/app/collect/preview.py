"""Graph data of one saved training recording: a short time-domain slice and the spectrum of all of it."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import numpy as np

TIME_WINDOW_S = 1.0
SEGMENT = 4096  # FFT length: about 0.24 Hz per bin at 1 kHz
MAX_HZ = 260.0  # accelerometer bandwidth of the MPU-6050; nothing above it is meaningful


def read_recording(path: Path, sample_id: int) -> tuple[np.ndarray, np.ndarray]:
    """(t, velocity (n, 3)) of the rows carrying `sample_id`. Damaged rows are skipped."""
    wanted = str(sample_id)
    rows: list[tuple[float, float, float, float]] = []
    with path.open(newline="", encoding="utf-8", errors="replace") as fh:
        for r in csv.reader(fh):
            if len(r) < 6 or r[4] != wanted:
                continue
            try:
                rows.append((float(r[0]), float(r[1]), float(r[2]), float(r[3])))
            except ValueError:
                continue
    data = np.asarray(rows, dtype=float).reshape(-1, 4)
    return data[:, 0], data[:, 1:]


def amplitude_spectrum(vel: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """Peak amplitude per bin, RMS-averaged over half-overlapping Hann segments. vel shape (n, 3)."""
    n = min(SEGMENT, len(vel))
    window = np.hanning(n)
    power = 0.0
    starts = range(0, len(vel) - n + 1, max(1, n // 2))
    for start in starts:
        seg = vel[start : start + n]
        amp = np.abs(np.fft.rfft((seg - seg.mean(axis=0)) * window[:, None], axis=0)) * (2.0 / window.sum())
        power = power + amp**2
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    keep = freqs <= MAX_HZ
    return freqs[keep], np.sqrt(power / len(starts))[keep]


def build_preview(path: Path, sample_id: int) -> dict[str, Any] | None:
    """None when the file holds too little of this recording to draw."""
    t, vel = read_recording(path, sample_id)
    if len(t) < 16 or t[-1] <= t[0]:
        return None
    fs = (len(t) - 1) / (t[-1] - t[0])
    head = t - t[0] < TIME_WINDOW_S
    hz, spec = amplitude_spectrum(vel, fs)

    def axes(values: np.ndarray) -> dict[str, list[float]]:
        return {k: np.round(values[:, i], 4).tolist() for i, k in enumerate("xyz")}

    return {
        "sample_rate_hz": round(float(fs), 1),
        "time": {"t": np.round(t[head], 4).tolist(), **axes(vel[head])},
        "spectrum": {"hz": np.round(hz, 3).tolist(), **axes(spec)},
    }
