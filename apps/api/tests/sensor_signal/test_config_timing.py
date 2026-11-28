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


@pytest.mark.parametrize("rate", [300.0, 800.0, 600.0, 750.0, 999.0])
def test_only_1000_over_n_rates_accepted(rate):
    with pytest.raises(ConfigError, match="1000/n.*datasheet verification"):
        make(sample_rate_hz=rate)


@pytest.mark.parametrize("rate", [1000.0, 500.0, 250.0, 200.0, 100.0, 1000.0 / 3])
def test_1000_over_n_rates_accepted(rate):
    assert make(sample_rate_hz=rate).sample_rate_divider >= 0


def test_divider_range_still_enforced():
    with pytest.raises(ConfigError):
        make(sample_rate_hz=25.0, dlpf_cfg=0)  # 1000/40 ok, but 8000/25 - 1 = 319 > 255
    assert make(sample_rate_hz=25.0, dlpf_cfg=3).sample_rate_divider == 39


def test_config_alias_risk():
    assert make(sample_rate_hz=200.0, dlpf_cfg=0).alias_risk is True
    assert make(sample_rate_hz=1000.0, dlpf_cfg=0).alias_risk is False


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
    """AST scan: only the diagnostic modules may touch time/datetime, and only the allow-listed names."""
    import ast
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2] / "app"
    # file -> names allowed from the time module (monotonic is injected as a diagnostic clock / sleep for polling)
    allowed = {"mpu6050.py": {"monotonic", "sleep"}}
    bad_modules = {"time", "datetime", "calendar", "timeit"}
    seen_allowed = set()
    for pkg in ("sensor", "analysis"):
        for f in (root / pkg).glob("*.py"):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            ok = allowed.get(f.name, set())
            module_aliases = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        if a.name.split(".")[0] in bad_modules:
                            assert f.name in allowed and a.name == "time", (f, a.name)
                            module_aliases.add(a.asname or a.name)
                elif isinstance(node, ast.ImportFrom):
                    assert (node.module or "").split(".")[0] not in bad_modules, (f, node.module)
                elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    if node.value.id in module_aliases:
                        assert node.attr in {"monotonic", "sleep"}, (f, node.attr)
                        seen_allowed.add(node.attr)
            # any use of a time-module alias or of risky bare names
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id in {"perf_counter", "time_ns", "utcnow", "today"}:
                    raise AssertionError((f, node.id))
    assert seen_allowed == {"monotonic", "sleep"}  # the scan really inspected mpu6050.py
