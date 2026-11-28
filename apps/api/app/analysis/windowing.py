"""Fixed-size windowing over SampleBlocks with completeness flags.

Window time = window_index * (size - overlap) / sample_rate, counted from the start of the capture session
(contracts/features.md). A window that covers known-lost samples is emitted with ``complete=False``. An
unknown loss (FIFO overflow / I2C error) or a gap larger than ``max_gap_fill_samples`` breaks the index
sequence: the partial buffer is discarded, a new capture session starts and window_index restarts at 0.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from app.sensor.source import SampleBlock
from app.sensor.timing import SessionClock, absolute_time_s, relative_time_s


@dataclass(frozen=True)
class WindowSpec:
    size: int
    overlap: int  # both TBD in contracts/features.md: no defaults on purpose

    def __post_init__(self) -> None:
        if self.size < 2:
            raise ValueError("window size must be >= 2")
        if not 0 <= self.overlap < self.size:
            raise ValueError("overlap must satisfy 0 <= overlap < size")

    @property
    def hop(self) -> int:
        return self.size - self.overlap


@dataclass(frozen=True)
class Window:
    data: np.ndarray  # (3, size) in g, raw (DC not removed); lost samples are zero-filled
    session_id: int  # local counter of capture sessions seen by this Windower
    window_index: int
    start_sample: int  # session sample index of data[:, 0]
    sample_rate_hz: float
    t_start_s: float  # session-relative: start_sample / sample_rate
    complete: bool
    invalid_samples: int
    time_synced: bool
    abs_start_utc_s: float | None  # None unless the session clock is synced


class Windower:
    def __init__(
        self,
        spec: WindowSpec,
        sample_rate_hz: float,
        clock_provider: Callable[[int], SessionClock] | None = None,
        max_gap_fill_samples: int | None = None,
    ) -> None:
        self.spec = spec
        self.sample_rate_hz = float(sample_rate_hz)
        self._provider = clock_provider or (lambda session_id: SessionClock())
        self._max_gap = max_gap_fill_samples if max_gap_fill_samples is not None else 4 * spec.size
        self.session_id = 0
        self.session_breaks = 0
        self._start_session()

    def _start_session(self) -> None:
        self._clock = self._provider(self.session_id)
        self._buf = np.empty((0, 3))
        self._valid = np.empty(0, dtype=bool)
        self._buf_start = 0  # session index of _buf[0]
        self._window_index = 0
        self._expected_index = 0

    def _break_session(self) -> None:
        self.session_breaks += 1
        self.session_id += 1
        self._start_session()

    def push(self, block: SampleBlock) -> list[Window]:
        broke = False
        if block.unknown_loss_before or block.overflow:
            self._break_session()
            broke = True
        lost = block.lost_before
        if lost > self._max_gap:
            if not broke:
                self._break_session()
            broke = True
            lost = 0
        if not broke and block.start_index != self._expected_index + lost:
            raise ValueError(
                f"block start_index {block.start_index} inconsistent with expected "
                f"{self._expected_index} + lost {lost}"
            )
        if lost > 0:
            self._append(np.zeros((lost, 3)), np.zeros(lost, dtype=bool))
        if len(block) > 0:
            self._append(block.samples, np.ones(len(block), dtype=bool))
        self._expected_index = self._buf_start + len(self._buf)
        return self._drain()

    def _append(self, samples: np.ndarray, valid: np.ndarray) -> None:
        self._buf = np.concatenate([self._buf, samples])
        self._valid = np.concatenate([self._valid, valid])

    def _drain(self) -> list[Window]:
        out: list[Window] = []
        size, hop = self.spec.size, self.spec.hop
        while len(self._buf) >= size:
            valid = self._valid[:size]
            invalid = int(size - valid.sum())
            start = self._buf_start
            out.append(
                Window(
                    data=self._buf[:size].T.copy(),
                    session_id=self.session_id,
                    window_index=self._window_index,
                    start_sample=start,
                    sample_rate_hz=self.sample_rate_hz,
                    t_start_s=relative_time_s(start, self.sample_rate_hz),
                    complete=invalid == 0,
                    invalid_samples=invalid,
                    time_synced=self._clock.time_synced,
                    abs_start_utc_s=absolute_time_s(self._clock, start, self.sample_rate_hz),
                )
            )
            self._buf = self._buf[hop:]
            self._valid = self._valid[hop:]
            self._buf_start += hop
            self._window_index += 1
        return out
