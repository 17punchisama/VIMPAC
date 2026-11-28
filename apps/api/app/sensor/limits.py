"""MPU6050 accelerometer limits recorded as system limits.

Every value below comes from the author's recollection of the MPU-6000/6050 datasheet and register map. None
of it has been re-checked against the datasheet in this repo (it is not vendored), and none of it has been
measured on hardware. Each entry carries ``verified=False`` until someone checks it; see
docs/hardware-checklist.md and docs/decisions/0007-sensor-signal-limits.md.

Nothing here compensates for the limits (no extrapolation, no gain correction above the bandwidth). The
analysis layer only *reports* them.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SystemLimit:
    name: str
    value: float
    unit: str
    source: str
    verified: bool = False


# Accelerometer internal output rate is fixed (the gyro rate is what DLPF_CFG changes).
ACCEL_MAX_OUTPUT_RATE_HZ = SystemLimit(
    "accel_max_output_rate", 1000.0, "Hz", "datasheet (recalled): accel output rate 1 kHz"
)

# Accelerometer bandwidth (-3 dB) per DLPF_CFG, from the register map (recalled).
ACCEL_BANDWIDTH_HZ_BY_DLPF: dict[int, float] = {
    0: 260.0,
    1: 184.0,
    2: 94.0,
    3: 44.0,
    4: 21.0,
    5: 10.0,
    6: 5.0,
}

# Gyro output rate (the base of SMPLRT_DIV) depends on DLPF_CFG: 8 kHz when the filter is off (0), else 1 kHz.
BASE_RATE_HZ_BY_DLPF: dict[int, float] = {0: 8000.0, **{k: 1000.0 for k in range(1, 7)}}

FIFO_SIZE_BYTES = SystemLimit("fifo_size", 1024.0, "bytes", "datasheet (recalled)")
ACCEL_SAMPLE_BYTES = 6  # 3 axes x int16, accel-only FIFO

SYSTEM_LIMITS: tuple[SystemLimit, ...] = (
    ACCEL_MAX_OUTPUT_RATE_HZ,
    SystemLimit(
        "accel_bandwidth_dlpf0", ACCEL_BANDWIDTH_HZ_BY_DLPF[0], "Hz", "datasheet (recalled): 260 Hz at DLPF_CFG=0"
    ),
    FIFO_SIZE_BYTES,
)


def accel_bandwidth_hz(dlpf_cfg: int) -> float:
    try:
        return ACCEL_BANDWIDTH_HZ_BY_DLPF[dlpf_cfg]
    except KeyError:
        raise ValueError(f"dlpf_cfg must be 0..6, got {dlpf_cfg}") from None


def alias_risk(sample_rate_hz: float, dlpf_cfg: int) -> bool:
    """True when sensor bandwidth > Nyquist. The MPU6050 has no anti-alias filter beyond its DLPF, so content
    between Nyquist and the bandwidth folds back below Nyquist and cannot be told apart from real content."""
    return accel_bandwidth_hz(dlpf_cfg) > sample_rate_hz / 2.0


def usable_max_frequency_hz(sample_rate_hz: float, dlpf_cfg: int) -> float:
    """Upper limit of the range that can be trusted: min(Nyquist, sensor bandwidth). Never extended.

    This is only a ceiling. When ``alias_risk`` is True the range BELOW this value is not clean either (folded
    content can land anywhere below Nyquist), so callers must also surface the alias warning rather than treat
    everything under the ceiling as reliable. Prefer a DLPF_CFG whose bandwidth is below fs/2.
    """
    return min(sample_rate_hz / 2.0, accel_bandwidth_hz(dlpf_cfg))
