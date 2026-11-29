"""Fixed-size windowing over SampleBlocks with completeness flags.

Window time = window_index * (size - overlap) / sample_rate, counted from the start of the capture session
(contracts/features.md). A window that covers known-lost samples is emitted with ``complete=False``.

An unknown loss (FIFO overflow / I2C error) or a known gap larger than ``max_gap_fill_samples`` breaks the
index sequence, so the time formula cannot continue. Handling, consistent with capture_sessions in
contracts/db-schema.sql (UNIQUE(session_id, window_index), window_index restarts per session):
1. a closing window is emitted for the buffered samples of the old session, padded with invalid zeros, with
   complete=False (and unknown_loss=True for unknown loss), so the loss leaves a flagged row;
2. a new capture session starts and window_index restarts at 0.
An overflow-triggered FIFO reset is treated like the contract's "reader restart" event.

Session mapping: ``Window.session_id`` is an ordinal (0, 1, ...) local to one Windower. ``clock_provider`` is called
exactly once per session, with that ordinal, when the session starts (session 0 at construction). The caller
creates the capture_sessions row there and maps ordinal -> capture_sessions.id. A break before any sample was
received in the session does not start a new session (nothing to flag).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from app.analysis.quality import QualityTracker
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
    session_id: int  # session ordinal local to this Windower (see module doc)
    window_index: int
    start_sample: int  # session sample index of data[:, 0]
    sample_rate_hz: float
    t_start_s: float  # session-relative: start_sample / sample_rate
    complete: bool
    invalid_samples: int  # zero-filled padding in this window (maps to dropped_samples); on an unknown-loss closing
    # window this is padding, NOT the amount lost (that amount is unknown)
    time_synced: bool
    abs_start_utc_s: float | None  # None unless the session clock is synced
    unknown_loss: bool = False  # closing window of a session ended by an overflow / I2C error


class Windower:
    def __init__(
        self,
        spec: WindowSpec,
        sample_rate_hz: float,
        clock_provider: Callable[[int], SessionClock] | None = None,
        max_gap_fill_samples: int | None = None,
        quality: QualityTracker | None = None,
    ) -> None:
        """If ``quality`` is given the Windower feeds it every block, window and session break itself; the
        caller must then not feed it again."""
        self.spec = spec
        self.sample_rate_hz = float(sample_rate_hz)
        self._provider = clock_provider or (lambda session_id: SessionClock())
        self._max_gap = max_gap_fill_samples if max_gap_fill_samples is not None else 4 * spec.size
        self._quality = quality
        self.session_id = 0
        self.session_breaks = 0
        self._src_offset = 0  # source start_index - session index (see module doc)
        self._start_session()

    def _start_session(self) -> None:
        self._clock = self._provider(self.session_id)
        self._buf = np.empty((0, 3))
        self._valid = np.empty(0, dtype=bool)
        self._buf_start = 0  # session index of _buf[0]
        self._window_index = 0
        self._expected_index = 0  # session index of the next sample
        self._session_samples = 0  # samples (delivered or zero-filled) seen in this session

    def _break_session(self, unknown: bool) -> list[Window]:
        """Close the current session with a flagged window and start the next one."""
        if self._session_samples == 0:
            return []  # nothing received yet: no data to flag, keep the (empty) session
        size = self.spec.size
        data = np.zeros((size, 3))
        n = min(len(self._buf), size)
        data[:n] = self._buf[:n]
        valid = np.zeros(size, dtype=bool)
        valid[:n] = self._valid[:n]
        closing = self._make_window(data, int(size - valid.sum()), complete=False, unknown=unknown)
        self.session_breaks += 1
        self.session_id += 1
        if self._quality is not None:
            self._quality.record_session_break()
        self._start_session()
        return [closing]

    def push(self, block: SampleBlock) -> list[Window]:
        if self._quality is not None:
            self._quality.record_block(block)
        out: list[Window] = []
        broke = False
        if block.unknown_loss_before or block.overflow:
            if block.start_index != 0:
                raise ValueError("block after an unknown loss must restart at start_index 0")
            out += self._break_session(unknown=True)
            broke = True
            self._src_offset = 0
        lost = block.lost_before
        if lost > self._max_gap:
            if not broke:
                out += self._break_session(unknown=False)
            broke = True
            lost = 0
            self._src_offset = block.start_index  # new session starts at this block's first sample
        session_start = block.start_index - self._src_offset
        if not broke and session_start != self._expected_index + lost:
            raise ValueError(
                f"block start_index {block.start_index} inconsistent with expected "
                f"{self._expected_index + self._src_offset} + lost {lost}"
            )
        if lost > 0:
            self._append(np.zeros((lost, 3)), np.zeros(lost, dtype=bool))
        if len(block) > 0:
            self._append(block.samples, np.ones(len(block), dtype=bool))
        self._expected_index = self._buf_start + len(self._buf)
        out += self._drain()
        if self._quality is not None:
            for w in out:
                self._quality.record_window(w.complete)
        return out

    def _append(self, samples: np.ndarray, valid: np.ndarray) -> None:
        self._buf = np.concatenate([self._buf, samples])
        self._valid = np.concatenate([self._valid, valid])
        self._session_samples += len(samples)

    def _make_window(self, data: np.ndarray, invalid: int, complete: bool, unknown: bool = False) -> Window:
        start = self._buf_start
        return Window(
            data=data.T.copy(),
            session_id=self.session_id,
            window_index=self._window_index,
            start_sample=start,
            sample_rate_hz=self.sample_rate_hz,
            t_start_s=relative_time_s(start, self.sample_rate_hz),
            complete=complete,
            invalid_samples=invalid,
            time_synced=self._clock.time_synced,
            abs_start_utc_s=absolute_time_s(self._clock, start, self.sample_rate_hz),
            unknown_loss=unknown,
        )

    def _drain(self) -> list[Window]:
        out: list[Window] = []
        size, hop = self.spec.size, self.spec.hop
        while len(self._buf) >= size:
            invalid = int(size - self._valid[:size].sum())
            out.append(self._make_window(self._buf[:size], invalid, complete=invalid == 0))
            self._buf = self._buf[hop:]
            self._valid = self._valid[hop:]
            self._buf_start += hop
            self._window_index += 1
        return out
