"""Deterministic synthetic vibration signals (numpy PCG64 with explicit seed). NOT real MPU6050 data."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

SCENARIOS = ("normal", "imbalance", "noise")


def synthesize(
    scenario: str,
    n: int,
    sample_rate_hz: float,
    seed: int = 0,
    f0_hz: float = 25.0,
    noise_g: float = 0.005,
) -> np.ndarray:
    """Return (n, 3) acceleration in g. Index i is at time i / sample_rate_hz. z carries a 1 g DC (gravity)
    offset so DC removal is exercised.

    normal:    shaft-rate tone at f0 on all axes plus light noise.
    imbalance: imbalance-like: strong 1x tone on x/y and a weaker 2x harmonic.
    noise:     broadband noise only (sigma 10x noise_g) plus the gravity offset.
    """
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r}")
    rng = np.random.default_rng(seed)
    t = np.arange(n) / sample_rate_hz
    phases = rng.uniform(0, 2 * np.pi, size=(3, 2))
    out = np.empty((n, 3))
    amp1 = {"normal": (0.05, 0.03, 0.02), "imbalance": (0.25, 0.20, 0.05), "noise": (0.0, 0.0, 0.0)}[scenario]
    amp2 = {"normal": (0.0, 0.0, 0.0), "imbalance": (0.06, 0.05, 0.0), "noise": (0.0, 0.0, 0.0)}[scenario]
    sigma = noise_g * (10.0 if scenario == "noise" else 1.0)
    for ax in range(3):
        out[:, ax] = (
            amp1[ax] * np.sin(2 * np.pi * f0_hz * t + phases[ax, 0])
            + amp2[ax] * np.sin(2 * np.pi * 2 * f0_hz * t + phases[ax, 1])
            + rng.normal(0.0, sigma, n)
        )
    out[:, 2] += 1.0
    return out


def drop_samples(full: np.ndarray, gaps: Sequence[tuple[int, int]]) -> tuple[np.ndarray, list[int], list[int]]:
    """Remove samples. gaps are (start_index, length) in the full index space, non-overlapping and not
    adjacent. Returns delivered samples plus (gap_positions, gap_lengths) as used by ArraySource.
    """
    keep = np.ones(len(full), dtype=bool)
    ordered = sorted(gaps)
    prev_end = -1
    for start, length in ordered:
        if length < 1 or start < 0 or start + length > len(full):
            raise ValueError(f"bad gap {(start, length)}")
        if start <= prev_end:
            raise ValueError("gaps must not overlap or touch")
        keep[start : start + length] = False
        prev_end = start + length
    delivered = int(keep.sum())
    positions: list[int] = []
    lengths: list[int] = []
    removed = 0
    for start, length in ordered:
        pos = start - removed
        removed += length
        if pos >= delivered:  # trailing gap: nothing delivered after it, cannot be represented
            continue
        positions.append(pos)
        lengths.append(length)
    return full[keep], positions, lengths
