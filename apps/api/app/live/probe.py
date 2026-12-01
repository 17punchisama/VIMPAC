"""SensorService for the API process: reports whether the MPU-6050 answers on I2C (WHO_AM_I read).

The API never streams samples itself: live measuring (app.live) and recording (app.collect) open the sensor
only while a session runs. While one of them is active the probe does not touch the bus and reports the last
known answer.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

I2C_BUS, ADDR, REG_WHO_AM_I = 1, 0x68, 0x75


def _read_who_am_i() -> bool:
    try:
        import smbus2

        bus = smbus2.SMBus(I2C_BUS)
        try:
            bus.read_byte_data(ADDR, REG_WHO_AM_I)
        finally:
            bus.close()
        return True
    except (ImportError, OSError):
        return False


class ProbeSensor:
    def __init__(
        self,
        busy: Callable[[], bool] = lambda: False,
        read: Callable[[], bool] = _read_who_am_i,
        ttl_s: float = 5.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._busy, self._read, self._ttl, self._mono = busy, read, ttl_s, monotonic
        self._last = False
        self._at = -1e9

    def sensor_ok(self) -> bool:
        if self._busy():
            return True  # a session is reading it right now
        now = self._mono()
        if now - self._at >= self._ttl:
            self._last, self._at = self._read(), now
        return self._last

    def latest_signal(self) -> dict[str, Any] | None:
        return None

    def apply_config(self, sample_rate_hz: float, range_g: int) -> None:
        return None

    def on_machine_activated(self, machine_id: int) -> None:
        return None
