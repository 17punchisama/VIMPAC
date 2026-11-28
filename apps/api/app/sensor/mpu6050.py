"""MPU6050 accelerometer reader over the I2C FIFO, written against a bus abstraction.

UNVERIFIED ON HARDWARE. Register addresses and bit layouts are from the author's recollection of the MPU-6000/
6050 register map and have only been exercised against a fake bus (tests/sensor_signal/fake_bus.py). Items to
confirm on the Pi are listed in docs/hardware-checklist.md.

Design points:
- Sample time is never taken from here: blocks carry indices, time comes from index / sample rate.
- A FIFO overflow (or an I2C error) loses an unknown number of samples and can leave the byte stream
  misaligned. The reader resets the FIFO and reports ``unknown_loss_before`` so the consumer starts a new
  capture session. Samples read around an overflow are discarded rather than trusted.
- Samples lost without an overflow flag or I2C error (for example the host reading too slowly but the FIFO not
  yet full) cannot be detected here; the rate estimate in analysis/quality.py is the only indirect signal.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

import numpy as np

from app.sensor.config import ACCEL_FS_SEL, SensorConfig
from app.sensor.limits import ACCEL_SAMPLE_BYTES, FIFO_SIZE_BYTES
from app.sensor.source import SampleBlock, SampleSource

# Register map (recalled, unverified)
REG_SMPLRT_DIV = 0x19
REG_CONFIG = 0x1A
REG_ACCEL_CONFIG = 0x1C
REG_FIFO_EN = 0x23
REG_INT_ENABLE = 0x38
REG_INT_STATUS = 0x3A
REG_USER_CTRL = 0x6A
REG_PWR_MGMT_1 = 0x6B
REG_FIFO_COUNT_H = 0x72
REG_FIFO_R_W = 0x74
REG_WHO_AM_I = 0x75

FIFO_EN_ACCEL = 0x08
USER_CTRL_FIFO_EN = 0x40
USER_CTRL_FIFO_RESET = 0x04
INT_STATUS_FIFO_OFLOW = 0x10
PWR_DEVICE_RESET = 0x80
RESET_SETTLE_S = 0.1


class I2CBus(Protocol):
    """Subset of the smbus2.SMBus API used by the reader."""

    def read_byte_data(self, i2c_addr: int, register: int) -> int: ...

    def write_byte_data(self, i2c_addr: int, register: int, value: int) -> None: ...

    def read_i2c_block_data(self, i2c_addr: int, register: int, length: int) -> list[int]: ...


class SensorIdentityError(RuntimeError):
    pass


def open_smbus2_bus(bus_number: int) -> I2CBus:
    """Real bus adapter. Imports smbus2 lazily; smbus2 is NOT in requirements.txt (see docs/requests.md)."""
    from smbus2 import SMBus  # type: ignore[import-not-found]

    return SMBus(bus_number)  # type: ignore[no-any-return]


class I2CFifoSource(SampleSource):
    def __init__(
        self,
        config: SensorConfig,
        bus: I2CBus,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._cfg = config
        self._bus = bus
        self._monotonic = monotonic  # diagnostics only, never sample time
        self._sleep = sleep
        self._next_index = 0
        self.overflow_count = 0
        self.io_error_count = 0

    @property
    def sample_rate_hz(self) -> float:
        return self._cfg.sample_rate_hz

    @property
    def accel_range_g(self) -> int:
        return self._cfg.accel_range_g

    # -- setup -----------------------------------------------------------------------------------------
    def open(self) -> None:
        cfg, addr, bus = self._cfg, self._cfg.i2c_address, self._bus
        if cfg.expected_who_am_i is not None:
            who = bus.read_byte_data(addr, REG_WHO_AM_I)
            if who != cfg.expected_who_am_i:
                raise SensorIdentityError(f"WHO_AM_I=0x{who:02X}, expected 0x{cfg.expected_who_am_i:02X}")
        bus.write_byte_data(addr, REG_PWR_MGMT_1, PWR_DEVICE_RESET)
        self._sleep(RESET_SETTLE_S)
        bus.write_byte_data(addr, REG_PWR_MGMT_1, cfg.clock_source & 0x07)  # clears SLEEP
        bus.write_byte_data(addr, REG_SMPLRT_DIV, cfg.sample_rate_divider)
        bus.write_byte_data(addr, REG_CONFIG, cfg.dlpf_cfg & 0x07)
        bus.write_byte_data(addr, REG_ACCEL_CONFIG, ACCEL_FS_SEL[cfg.accel_range_g] << 3)
        bus.write_byte_data(addr, REG_INT_ENABLE, 0x00)
        self._reset_fifo()
        self._next_index = 0

    def close(self) -> None:
        # Stop FIFO accumulation. Leave the device configured; power handling is a hardware-checklist item.
        self._bus.write_byte_data(self._cfg.i2c_address, REG_FIFO_EN, 0x00)
        self._bus.write_byte_data(self._cfg.i2c_address, REG_USER_CTRL, 0x00)

    def _reset_fifo(self) -> None:
        addr, bus = self._cfg.i2c_address, self._bus
        bus.write_byte_data(addr, REG_FIFO_EN, 0x00)
        bus.write_byte_data(addr, REG_USER_CTRL, USER_CTRL_FIFO_RESET)
        bus.write_byte_data(addr, REG_USER_CTRL, USER_CTRL_FIFO_EN)
        bus.write_byte_data(addr, REG_FIFO_EN, FIFO_EN_ACCEL)

    # -- reading ---------------------------------------------------------------------------------------
    def read_block(self) -> SampleBlock:
        """Non-blocking: returns whatever whole samples are in the FIFO (possibly none). The caller polls."""
        try:
            return self._read_block()
        except OSError:
            self.io_error_count += 1
            return self._loss_block(overflow=False)

    def _read_block(self) -> SampleBlock:
        addr, bus = self._cfg.i2c_address, self._bus
        if bus.read_byte_data(addr, REG_INT_STATUS) & INT_STATUS_FIFO_OFLOW:
            return self._loss_block(overflow=True)
        hi, lo = bus.read_i2c_block_data(addr, REG_FIFO_COUNT_H, 2)
        count = (hi << 8) | lo
        if count >= FIFO_SIZE_BYTES.value:
            return self._loss_block(overflow=True)
        n = min(count // ACCEL_SAMPLE_BYTES, self._cfg.max_block_samples)
        raw = bytearray()
        remaining = n * ACCEL_SAMPLE_BYTES
        while remaining > 0:
            chunk = min(remaining, self._cfg.fifo_chunk_bytes)
            data = bus.read_i2c_block_data(addr, REG_FIFO_R_W, chunk)
            if len(data) != chunk:
                raise OSError(f"short FIFO read: {len(data)} of {chunk} bytes")
            raw.extend(data)
            remaining -= chunk
        # An overflow that happened while reading makes the bytes untrustworthy: discard them.
        if bus.read_byte_data(addr, REG_INT_STATUS) & INT_STATUS_FIFO_OFLOW:
            return self._loss_block(overflow=True)
        now = self._monotonic()
        if n == 0:
            return SampleBlock(np.empty((0, 3)), self._next_index, host_monotonic_s=now)
        counts = np.frombuffer(bytes(raw), dtype=">i2").reshape(n, 3).astype(np.float64)
        block = SampleBlock(counts / self._cfg.lsb_per_g, self._next_index, host_monotonic_s=now)
        self._next_index += n
        return block

    def _loss_block(self, overflow: bool) -> SampleBlock:
        if overflow:
            self.overflow_count += 1
        self._reset_fifo()  # an OSError here propagates: the bus is unusable
        self._next_index = 0  # new capture session; the old index sequence is broken
        return SampleBlock(
            np.empty((0, 3)),
            0,
            unknown_loss_before=True,
            overflow=overflow,
            host_monotonic_s=self._monotonic(),
        )
