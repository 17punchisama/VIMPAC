"""Fake I2C bus that imitates the MPU6050 FIFO closely enough to unit-test the reader.

Behaviour is modelled on the register map as recalled by the author, NOT on a real device.
"""

from __future__ import annotations

import numpy as np

from app.sensor import mpu6050 as r


class FakeMPU6050Bus:
    def __init__(self, address: int = 0x68, who_am_i: int = 0x68) -> None:
        self.address = address
        self.regs: dict[int, int] = {r.REG_WHO_AM_I: who_am_i}
        self.writes: list[tuple[int, int]] = []
        self.fifo = bytearray()
        self.overflow_flag = False
        self.fail_next_reads = 0  # raise OSError on this many upcoming block reads

    def feed_raw(self, raw: np.ndarray) -> None:
        """Append int16 samples shape (n, 3) big-endian. Overflow drops the oldest bytes, as real FIFOs do."""
        self.fifo.extend(np.asarray(raw, dtype=">i2").tobytes())
        if len(self.fifo) > 1024:
            self.fifo = self.fifo[-1024:]  # 1024 % 6 != 0: leaves the stream misaligned
            self.overflow_flag = True

    def _check(self, addr: int) -> None:
        if addr != self.address:
            raise OSError(121, "Remote I/O error")

    def read_byte_data(self, i2c_addr: int, register: int) -> int:
        self._check(i2c_addr)
        if register == r.REG_INT_STATUS:
            value = r.INT_STATUS_FIFO_OFLOW if self.overflow_flag else 0
            self.overflow_flag = False  # cleared on read
            return value
        return self.regs.get(register, 0)

    def write_byte_data(self, i2c_addr: int, register: int, value: int) -> None:
        self._check(i2c_addr)
        self.writes.append((register, value))
        self.regs[register] = value
        if register == r.REG_USER_CTRL and value & r.USER_CTRL_FIFO_RESET:
            self.fifo.clear()

    def read_i2c_block_data(self, i2c_addr: int, register: int, length: int) -> list[int]:
        self._check(i2c_addr)
        if length > 32:
            raise OSError("SMBus block limit")
        if register == r.REG_FIFO_COUNT_H:
            if self.fail_next_reads:
                self.fail_next_reads -= 1
                raise OSError(5, "I/O error")
            n = len(self.fifo)
            return [n >> 8, n & 0xFF][:length]
        if register == r.REG_FIFO_R_W:
            out = list(self.fifo[:length])
            del self.fifo[:length]
            return out
        raise OSError("unexpected register")
