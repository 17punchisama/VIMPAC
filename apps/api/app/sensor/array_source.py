"""Sources backed by an in-memory array: ArraySource (base), ReplaySource (file), MockSource (synthetic)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from app.sensor.source import SampleBlock, SampleSource
from app.sensor.synthetic import SCENARIOS, drop_samples, synthesize

REPLAY_FORMAT_VERSION = 1


class ArraySource(SampleSource):
    """Serves delivered samples in blocks, inserting known gaps.

    gap_positions[i] is an index into ``samples`` (strictly increasing, 0 <= p < n); gap_lengths[i] samples
    were lost immediately before ``samples[p]``.
    """

    def __init__(
        self,
        samples: np.ndarray,
        sample_rate_hz: float,
        accel_range_g: int,
        block_size: int = 64,
        gap_positions: Sequence[int] = (),
        gap_lengths: Sequence[int] = (),
    ) -> None:
        samples = np.asarray(samples, dtype=np.float64)
        if samples.ndim != 2 or samples.shape[1] != 3:
            raise ValueError("samples must have shape (n, 3)")
        if block_size < 1:
            raise ValueError("block_size must be >= 1")
        if len(gap_positions) != len(gap_lengths):
            raise ValueError("gap_positions and gap_lengths differ in length")
        pos = [int(p) for p in gap_positions]
        if any(b <= a for a, b in zip(pos, pos[1:], strict=False)) or any(not 0 <= p < len(samples) for p in pos):
            raise ValueError("gap_positions must be strictly increasing and inside the sample array")
        if any(int(n) < 1 for n in gap_lengths):
            raise ValueError("gap_lengths must be >= 1")
        self._samples = samples
        self._fs = float(sample_rate_hz)
        self._range = int(accel_range_g)
        self._block = block_size
        self._gaps = dict(zip(pos, (int(n) for n in gap_lengths), strict=True))
        self._cuts = sorted(pos)
        self.reset()

    @property
    def sample_rate_hz(self) -> float:
        return self._fs

    @property
    def accel_range_g(self) -> int:
        return self._range

    def reset(self) -> None:
        self._pos = 0
        self._index = 0

    def read_block(self) -> SampleBlock | None:
        n = len(self._samples)
        if self._pos >= n:
            return None
        lost = self._gaps.get(self._pos, 0)
        self._index += lost
        end = min(self._pos + self._block, n)
        for cut in self._cuts:
            if self._pos < cut < end:
                end = cut
                break
        chunk = self._samples[self._pos : end]
        block = SampleBlock(chunk.copy(), self._index, lost_before=lost)
        self._index += len(chunk)
        self._pos = end
        return block


class ReplaySource(ArraySource):
    """Reads an .npz file. Keys: samples (n,3) in g, sample_rate_hz, accel_range_g, gap_positions,
    gap_lengths, meta_json (JSON string with format_version, synthetic: bool, description)."""

    def __init__(self, path: str | Path, block_size: int = 64) -> None:
        with np.load(Path(path), allow_pickle=False) as data:
            meta = json.loads(str(data["meta_json"]))
            if meta.get("format_version") != REPLAY_FORMAT_VERSION:
                raise ValueError(f"unsupported replay format: {meta.get('format_version')}")
            super().__init__(
                data["samples"],
                float(data["sample_rate_hz"]),
                int(data["accel_range_g"]),
                block_size,
                data["gap_positions"].tolist(),
                data["gap_lengths"].tolist(),
            )
        self.meta = meta


class MockSource(ArraySource):
    """Synthetic signals for tests and development. Not a model of real MPU6050 output."""

    def __init__(
        self,
        scenario: str,
        n_samples: int,
        sample_rate_hz: float,
        accel_range_g: int = 2,
        seed: int = 0,
        block_size: int = 64,
        gaps: Sequence[tuple[int, int]] = (),
        **signal_kwargs: float,
    ) -> None:
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {scenario!r}; choose from {SCENARIOS}")
        full = synthesize(scenario, n_samples, sample_rate_hz, seed, **signal_kwargs)
        samples, positions, lengths = drop_samples(full, gaps)
        super().__init__(samples, sample_rate_hz, accel_range_g, block_size, positions, lengths)
