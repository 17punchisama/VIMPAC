"""Sensor configuration. Register values are derived from this, never hard-coded in the reader."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any

from app.sensor.limits import (
    ACCEL_MAX_OUTPUT_RATE_HZ,
    ACCEL_SAMPLE_BYTES,
    BASE_RATE_HZ_BY_DLPF,
    alias_risk,
)

ACCEL_LSB_PER_G = {2: 16384.0, 4: 8192.0, 8: 4096.0, 16: 2048.0}
ACCEL_FS_SEL = {2: 0, 4: 1, 8: 2, 16: 3}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class SensorConfig:
    sample_rate_hz: float
    accel_range_g: int
    dlpf_cfg: int
    i2c_bus: int
    # No default on purpose: address must be confirmed on the Pi (docs/hardware-checklist.md).
    i2c_address: int
    # None disables the identity check (clones report other IDs). 0x68 is the datasheet value (unverified).
    expected_who_am_i: int | None = 0x68
    clock_source: int = 1  # PWR_MGMT_1 CLKSEL; 1 = PLL with X gyro (recalled recommendation, unverified)
    max_block_samples: int = 85
    fifo_chunk_bytes: int = 30  # SMBus block reads are limited to 32 bytes; must be a multiple of 6

    def __post_init__(self) -> None:
        if self.accel_range_g not in ACCEL_FS_SEL:
            raise ConfigError(f"accel_range_g must be one of {sorted(ACCEL_FS_SEL)}")
        if self.dlpf_cfg not in BASE_RATE_HZ_BY_DLPF:
            raise ConfigError("dlpf_cfg must be 0..6")
        if not 0 < self.sample_rate_hz <= ACCEL_MAX_OUTPUT_RATE_HZ.value:
            raise ConfigError(
                f"sample_rate_hz must be in (0, {ACCEL_MAX_OUTPUT_RATE_HZ.value}]: the accelerometer does not "
                "produce new data faster than that"
            )
        n = ACCEL_MAX_OUTPUT_RATE_HZ.value / self.sample_rate_hz
        if abs(n - round(n)) > 1e-6:
            raise ConfigError(
                f"sample_rate_hz={self.sample_rate_hz} is not of the form 1000/n (integer n). The accelerometer "
                "output rate is believed to be 1 kHz regardless of the 8 kHz gyro base, so other rates would "
                "resample it unevenly. This is pending datasheet verification on hardware "
                "(docs/hardware-checklist.md); only 1000/n rates are accepted until then."
            )
        _ = self.sample_rate_divider  # validates that the divider is reachable
        if not 0 <= self.i2c_address <= 0x7F:
            raise ConfigError("i2c_address must be a 7-bit address")
        if self.fifo_chunk_bytes % ACCEL_SAMPLE_BYTES or not 0 < self.fifo_chunk_bytes <= 32:
            raise ConfigError("fifo_chunk_bytes must be a multiple of 6 and <= 32")
        if self.max_block_samples < 1:
            raise ConfigError("max_block_samples must be >= 1")

    @property
    def sample_rate_divider(self) -> int:
        """SMPLRT_DIV so that base_rate / (1 + div) == sample_rate_hz exactly, else ConfigError."""
        ratio = BASE_RATE_HZ_BY_DLPF[self.dlpf_cfg] / self.sample_rate_hz
        div = round(ratio) - 1
        if not 0 <= div <= 255 or abs(ratio - (div + 1)) > 1e-9:
            raise ConfigError(
                f"sample_rate_hz={self.sample_rate_hz} is not exactly reachable with dlpf_cfg={self.dlpf_cfg} "
                f"(base {BASE_RATE_HZ_BY_DLPF[self.dlpf_cfg]} Hz / (1+div), div 0..255)"
            )
        return div

    @property
    def alias_risk(self) -> bool:
        """True when the analog bandwidth exceeds Nyquist: content above fs/2 is then folded into the spectrum."""
        return alias_risk(self.sample_rate_hz, self.dlpf_cfg)

    @property
    def lsb_per_g(self) -> float:
        return ACCEL_LSB_PER_G[self.accel_range_g]

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> SensorConfig:
        names = {f.name for f in fields(cls)}
        unknown = set(data) - names
        if unknown:
            raise ConfigError(f"unknown sensor config keys: {sorted(unknown)}")
        try:
            return cls(**data)
        except TypeError as exc:  # missing required key
            raise ConfigError(str(exc)) from exc
