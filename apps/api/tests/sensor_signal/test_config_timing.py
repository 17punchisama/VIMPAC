import pytest

from app.sensor.config import ConfigError, SensorConfig
from app.sensor.limits import accel_bandwidth_hz, usable_max_frequency_hz
from app.sensor.timing import SessionClock, absolute_time_s, relative_time_s


def make(**kw):
    base = dict(sample_rate_hz=1000.0, accel_range_g=2, dlpf_cfg=0, i2c_bus=1, i2c_address=0x68)
    base.update(kw)
    return SensorConfig(**base)


def test_divider_dlpf_off_uses_8khz_base():
    assert make(sample_rate_hz=1000.0, dlpf_cfg=0).sample_rate_divider == 7
    assert make(sample_rate_hz=500.0, dlpf_cfg=0).sample_rate_divider == 15


def test_divider_dlpf_on_uses_1khz_base():
    assert make(sample_rate_hz=1000.0, dlpf_cfg=3).sample_rate_divider == 0
    assert make(sample_rate_hz=200.0, dlpf_cfg=3).sample_rate_divider == 4


@pytest.mark.parametrize("rate", [1001.0, 0.0, -5.0, 3000.0])
def test_rate_out_of_range_rejected(rate):
    with pytest.raises(ConfigError):
        make(sample_rate_hz=rate)


def test_unreachable_rate_rejected():
    with pytest.raises(ConfigError):
        make(sample_rate_hz=300.0, dlpf_cfg=0)  # 8000/300 not an integer


@pytest.mark.parametrize("kw", [{"accel_range_g": 3}, {"dlpf_cfg": 7}, {"i2c_address": 0x80}, {"fifo_chunk_bytes": 31}])
def test_bad_values_rejected(kw):
    with pytest.raises(ConfigError):
        make(**kw)


def test_from_mapping_requires_address_and_rejects_unknown():
    with pytest.raises(ConfigError):
        SensorConfig.from_mapping({"sample_rate_hz": 1000.0, "accel_range_g": 2, "dlpf_cfg": 0, "i2c_bus": 1})
    with pytest.raises(ConfigError):
        SensorConfig.from_mapping(
            {"sample_rate_hz": 1000.0, "accel_range_g": 2, "dlpf_cfg": 0, "i2c_bus": 1, "i2c_address": 0x68, "x": 1}
        )


def test_lsb_per_g():
    assert make(accel_range_g=4).lsb_per_g == 8192.0


def test_usable_frequency_is_min_of_nyquist_and_bandwidth():
    assert accel_bandwidth_hz(0) == 260.0
    assert usable_max_frequency_hz(1000.0, 0) == 260.0
    assert usable_max_frequency_hz(400.0, 0) == 200.0
    assert usable_max_frequency_hz(1000.0, 3) == 44.0
    with pytest.raises(ValueError):
        accel_bandwidth_hz(7)


def test_time_is_index_over_rate():
    assert relative_time_s(500, 1000.0) == 0.5
    assert relative_time_s(0, 1000.0) == 0.0


def test_unsynced_clock_has_no_absolute_time():
    assert absolute_time_s(SessionClock(), 100, 1000.0) is None


def test_synced_clock_absolute_time():
    clk = SessionClock(time_synced=True, epoch_utc_s=1_000_000.0)
    assert absolute_time_s(clk, 2500, 1000.0) == pytest.approx(1_000_002.5)


def test_inconsistent_clock_rejected():
    with pytest.raises(ValueError):
        SessionClock(time_synced=True)
    with pytest.raises(ValueError):
        SessionClock(time_synced=False, epoch_utc_s=1.0)


def test_sensor_and_analysis_never_read_system_clock():
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[2] / "app"
    pattern = re.compile(r"time\.time\(|datetime\.(now|utcnow)|time\.time_ns")
    for pkg in ("sensor", "analysis"):
        for f in (root / pkg).glob("*.py"):
            assert not pattern.search(f.read_text(encoding="utf-8")), f
