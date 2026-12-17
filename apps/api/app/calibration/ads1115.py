"""ADS1115 reader for the reference sensor: continuous conversions, one read per ALERT/RDY pulse.

The ADS1115 data rate is only accurate to about +-10 %, so it is never assumed. The chip pulses ALERT/RDY after
every conversion; the Linux GPIO character device timestamps each pulse with the monotonic clock (no RTC needed)
and numbers it, so the caller can measure the real rate and see missed samples. GPIO access is the kernel's v2
ioctl interface through the stdlib, no new dependency; smbus2 is the one already used for the MPU-6050.

Wiring and principle: docs/hs-reference-setup.md.
"""

from __future__ import annotations

import os
import struct
from typing import Any

ADDR = 0x48  # ADDR pin to GND
REG_CONVERSION, REG_CONFIG, REG_LO_THRESH, REG_HI_THRESH = 0x00, 0x01, 0x02, 0x03
# AIN0 against GND, +-4.096 V, continuous, 860 SPS, comparator asserts after every conversion (active low)
CONFIG_RUN = 0xC2E0
CONFIG_POWER_DOWN = 0x8583  # the reset value: single-shot, powered down
FULL_SCALE_V = 4.096  # the input range selected in CONFIG_RUN; counts are signed 16 bit
SUPPLY_V = 3.3  # the chip's VDD: its input cannot read above this, whatever the range says
NOMINAL_SPS = 860

# linux/gpio.h, uAPI v2
REQUEST_SIZE = 592  # struct gpio_v2_line_request
GET_LINE_IOCTL = 0xC0000000 | (REQUEST_SIZE << 16) | (0xB4 << 8) | 0x07
FLAG_INPUT, FLAG_EDGE_FALLING, FLAG_BIAS_PULL_UP = 1 << 2, 1 << 5, 1 << 8
EVENT = struct.Struct("=QIIII24x")  # struct gpio_v2_line_event: timestamp_ns, id, offset, seqno, line_seqno
EVENT_BUFFER = 64


def line_request(line: int) -> bytearray:
    """struct gpio_v2_line_request asking for falling-edge events on one line."""
    req = bytearray(REQUEST_SIZE)
    struct.pack_into("=I", req, 0, line)  # offsets[0]
    struct.pack_into("=32s", req, 256, b"vimpac-hs")  # consumer
    struct.pack_into("=Q", req, 288, FLAG_INPUT | FLAG_EDGE_FALLING | FLAG_BIAS_PULL_UP)  # config.flags
    struct.pack_into("=II", req, 560, 1, EVENT_BUFFER)  # num_lines, event_buffer_size
    return req


def last_event(data: bytes) -> tuple[int, int] | None:
    """(line_seqno, timestamp_ns) of the newest event in what was read from the line, or None."""
    if len(data) < EVENT.size:
        return None
    ts, _id, _offset, _seqno, line_seqno = EVENT.unpack_from(data, (len(data) // EVENT.size - 1) * EVENT.size)
    return line_seqno, ts


def signed16(high: int, low: int) -> int:
    value = high << 8 | low
    return value - 0x10000 if value & 0x8000 else value


class Ads1115:
    """Opening starts the conversions; close() powers the chip down again. Raises OSError when not available."""

    def __init__(self, bus: int, rdy_gpio: int, gpiochip: str, address: int = ADDR) -> None:
        import fcntl  # Linux only, like smbus2 imported here so the rest runs on any PC

        import smbus2

        self._addr = address
        self._line: int | None = None
        self._bus: Any = smbus2.SMBus(bus)
        try:
            self._write(REG_CONFIG, CONFIG_POWER_DOWN)
            # High threshold MSB 1 and low threshold MSB 0 turn ALERT/RDY into a conversion-ready output
            self._write(REG_LO_THRESH, 0x0000)
            self._write(REG_HI_THRESH, 0x8000)
            req = line_request(rdy_gpio)
            chip = os.open(gpiochip, os.O_RDONLY)
            try:
                fcntl.ioctl(chip, GET_LINE_IOCTL, req, True)
            finally:
                os.close(chip)
            self._line = struct.unpack_from("=i", req, REQUEST_SIZE - 4)[0]  # fd
            self._write(REG_CONFIG, CONFIG_RUN)
        except BaseException:
            self.close()
            raise

    def _write(self, register: int, value: int) -> None:
        self._bus.write_i2c_block_data(self._addr, register, [value >> 8, value & 0xFF])

    def read(self, timeout: float) -> list[tuple[int, int, int]]:
        """Waits for ALERT/RDY; returns [(pulse number, counts, timestamp_ns)] with at most one sample.

        The chip keeps only its newest conversion, so when several pulses are waiting only that one is read; the
        jump in the pulse number tells the caller what was missed."""
        import select

        if self._line is None or not select.select([self._line], [], [], timeout)[0]:
            return []
        event = last_event(os.read(self._line, EVENT.size * EVENT_BUFFER))
        if event is None:
            return []
        high, low = self._bus.read_i2c_block_data(self._addr, REG_CONVERSION, 2)
        return [(event[0], signed16(high, low), event[1])]

    def close(self) -> None:
        try:
            self._write(REG_CONFIG, CONFIG_POWER_DOWN)
        except OSError:
            pass
        if self._line is not None:
            os.close(self._line)
            self._line = None
        self._bus.close()
