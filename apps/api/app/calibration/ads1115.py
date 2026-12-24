"""ADS1115 reader for the reference sensor: plain I2C polling of one channel, no ALERT/RDY pin.

The Hansford output used here is a slow 0-5 V DC level (velocity RMS), so nothing needs the converter's own
timing: the chip converts continuously and every read of the conversion register returns the newest result.
Sharing the I2C bus with the MPU-6050 (0x48 against 0x68) is enough, no GPIO is used.

Input range is +-6.144 V (the widest) because the output reaches 5 V. The module is powered from 5 V, so its input
may go up to VDD + 0.3 V; the module's I2C pull-ups must NOT go to 5 V, see docs/hs-reference-setup.md.
"""

from __future__ import annotations

import time
from typing import Any

ADDR = 0x48  # ADDR pin to GND
REG_CONVERSION, REG_CONFIG = 0x00, 0x01
# AIN0 against GND, +-6.144 V, continuous, 128 SPS, comparator and ALERT pin disabled
CONFIG_RUN = 0x4083
CONFIG_POWER_DOWN = 0x4183  # same, single-shot mode without starting a conversion: the chip idles
FULL_SCALE_V = 6.144  # the input range selected in CONFIG_RUN; counts are signed 16 bit
SETTLE_S = 0.05  # two conversions at 128 SPS before the first read is trusted


def signed16(high: int, low: int) -> int:
    value = high << 8 | low
    return value - 0x10000 if value & 0x8000 else value


def counts_to_volts(counts: int) -> float:
    return counts * FULL_SCALE_V / 32768


class Ads1115:
    """Opening starts the conversions; close() powers the chip down again. Raises OSError when not available."""

    def __init__(self, bus: int, address: int = ADDR) -> None:
        import smbus2  # Linux only, imported here so the rest runs on any PC

        self._addr = address
        self._bus: Any = smbus2.SMBus(bus)
        try:
            self._write(REG_CONFIG, CONFIG_RUN)
            time.sleep(SETTLE_S)
        except BaseException:
            self.close()
            raise

    def _write(self, register: int, value: int) -> None:
        self._bus.write_i2c_block_data(self._addr, register, [value >> 8, value & 0xFF])

    def read_volts(self) -> float:
        high, low = self._bus.read_i2c_block_data(self._addr, REG_CONVERSION, 2)
        return counts_to_volts(signed16(high, low))

    def close(self) -> None:
        try:
            self._write(REG_CONFIG, CONFIG_POWER_DOWN)
        except OSError:
            pass
        self._bus.close()
