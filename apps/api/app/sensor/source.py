"""SampleSource interface, shared by real hardware, replay files and synthetic mocks."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from types import TracebackType

import numpy as np


@dataclass(frozen=True)
class SampleBlock:
    """A contiguous run of samples, shape (n, 3) in g, axes x, y, z.

    start_index: index of the first sample in this capture session (delivered + known-lost samples count).
    lost_before: samples known to be missing immediately before this block (index advances over them).
    unknown_loss_before: samples were lost but their number is unknown (FIFO overflow, I2C error). The index
        sequence is broken, so the consumer must start a new capture session; start_index is then 0.
    overflow: a FIFO overflow was detected (implies unknown_loss_before for real hardware).
    host_monotonic_s: host monotonic clock at read time. Diagnostics only (rate/jitter); never used as
        sample time.
    """

    samples: np.ndarray
    start_index: int
    lost_before: int = 0
    unknown_loss_before: bool = False
    overflow: bool = False
    host_monotonic_s: float | None = None

    def __post_init__(self) -> None:
        if self.samples.ndim != 2 or self.samples.shape[1] != 3:
            raise ValueError("samples must have shape (n, 3)")
        if self.lost_before < 0 or self.start_index < 0:
            raise ValueError("start_index and lost_before must be >= 0")

    def __len__(self) -> int:
        return int(self.samples.shape[0])


class SampleSource(ABC):
    """read_block returns a block (possibly empty for live sources) or None at end of stream."""

    @property
    @abstractmethod
    def sample_rate_hz(self) -> float: ...

    @property
    @abstractmethod
    def accel_range_g(self) -> int: ...

    def open(self) -> None:  # noqa: B027 - optional hook
        pass

    def close(self) -> None:  # noqa: B027 - optional hook
        pass

    @abstractmethod
    def read_block(self) -> SampleBlock | None: ...

    def __enter__(self) -> "SampleSource":
        self.open()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()
