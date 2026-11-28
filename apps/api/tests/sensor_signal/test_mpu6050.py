import numpy as np
import pytest

from app.sensor import I2CFifoSource, SensorConfig
from app.sensor import mpu6050 as r
from app.sensor.mpu6050 import SensorIdentityError

from .fake_bus import FakeMPU6050Bus


def make(bus=None, **kw):
    cfg = dict(sample_rate_hz=1000.0, accel_range_g=4, dlpf_cfg=0, i2c_bus=1, i2c_address=0x68)
    cfg.update(kw)
    bus = bus or FakeMPU6050Bus()
    ticks = iter(range(1, 10_000))
    sleeps: list[float] = []
    src = I2CFifoSource(SensorConfig(**cfg), bus, monotonic=lambda: float(next(ticks)), sleep=sleeps.append)
    return src, bus, sleeps


def raw(n, start=0):
    base = np.arange(start, start + n, dtype=np.int16)
    return np.stack([base, -base, base * 2], axis=1)


def test_open_writes_registers_from_config():
    src, bus, sleeps = make(sample_rate_hz=500.0, accel_range_g=8, dlpf_cfg=0)
    src.open()
    assert bus.regs[r.REG_SMPLRT_DIV] == 15  # 8000/500 - 1
    assert bus.regs[r.REG_CONFIG] == 0
    assert bus.regs[r.REG_ACCEL_CONFIG] == 2 << 3
    assert bus.regs[r.REG_FIFO_EN] == r.FIFO_EN_ACCEL
    assert bus.regs[r.REG_USER_CTRL] == r.USER_CTRL_FIFO_EN
    assert sleeps == [r.RESET_SETTLE_S]


def test_open_changes_with_config():
    src, bus, _ = make(sample_rate_hz=200.0, accel_range_g=16, dlpf_cfg=3)
    src.open()
    assert bus.regs[r.REG_SMPLRT_DIV] == 4
    assert bus.regs[r.REG_CONFIG] == 3
    assert bus.regs[r.REG_ACCEL_CONFIG] == 3 << 3


def test_wrong_identity_rejected_and_check_can_be_disabled():
    bus = FakeMPU6050Bus(who_am_i=0x70)
    src, _, _ = make(bus)
    with pytest.raises(SensorIdentityError):
        src.open()
    src2, _, _ = make(FakeMPU6050Bus(who_am_i=0x70), expected_who_am_i=None)
    src2.open()


def test_wrong_address_surfaces_os_error():
    src, _, _ = make(FakeMPU6050Bus(address=0x69))
    with pytest.raises(OSError):
        src.open()


def test_reads_and_scales_samples():
    src, bus, _ = make(accel_range_g=4)
    src.open()
    bus.feed_raw(raw(10))
    blk = src.read_block()
    assert blk.samples.shape == (10, 3) and blk.start_index == 0
    np.testing.assert_allclose(blk.samples[:, 0], np.arange(10) / 8192.0, atol=1e-12)
    np.testing.assert_allclose(blk.samples[:, 1], -np.arange(10) / 8192.0, atol=1e-12)
    np.testing.assert_allclose(blk.samples[:, 2], 2 * np.arange(10) / 8192.0, atol=1e-12)
    assert blk.host_monotonic_s is not None and not blk.overflow


def test_negative_values_decode_signed():
    src, bus, _ = make(accel_range_g=2)
    src.open()
    bus.feed_raw(np.array([[-16384, 16384, -1]], dtype=np.int16))
    np.testing.assert_allclose(src.read_block().samples[0], [-1.0, 1.0, -1 / 16384])


def test_empty_fifo_returns_empty_block_and_indices_continue():
    src, bus, _ = make()
    src.open()
    assert len(src.read_block()) == 0
    bus.feed_raw(raw(5))
    a = src.read_block()
    bus.feed_raw(raw(5, 5))
    b = src.read_block()
    assert (a.start_index, b.start_index) == (0, 5)


def test_max_block_samples_and_chunked_reads():
    src, bus, _ = make(max_block_samples=7)
    src.open()
    bus.feed_raw(raw(20))
    assert len(src.read_block()) == 7
    assert len(src.read_block()) == 7
    assert len(src.read_block()) == 6


def test_partial_sample_bytes_are_left_in_fifo():
    src, bus, _ = make()
    src.open()
    bus.feed_raw(raw(3))
    bus.fifo.extend(b"\x00\x01\x02")  # half a sample
    assert len(src.read_block()) == 3
    assert len(bus.fifo) == 3


def test_overflow_resets_fifo_and_reports_unknown_loss():
    src, bus, _ = make()
    src.open()
    bus.feed_raw(raw(100))
    bus.feed_raw(raw(100))  # 1200 bytes > 1024: overflow + misaligned stream
    blk = src.read_block()
    assert blk.overflow and blk.unknown_loss_before and len(blk) == 0
    assert src.overflow_count == 1
    assert len(bus.fifo) == 0  # reset
    # recovery: next block is clean and starts a new session at index 0
    bus.feed_raw(raw(4))
    nxt = src.read_block()
    assert not nxt.overflow and nxt.start_index == 0 and len(nxt) == 4


def test_full_fifo_count_treated_as_overflow():
    src, bus, _ = make()
    src.open()
    bus.fifo.extend(bytes(1024))
    assert src.read_block().overflow


def test_io_error_reports_unknown_loss_without_overflow_flag():
    src, bus, _ = make()
    src.open()
    bus.feed_raw(raw(5))
    bus.fail_next_reads = 1
    blk = src.read_block()
    assert blk.unknown_loss_before and not blk.overflow
    assert src.io_error_count == 1 and src.overflow_count == 0
    assert len(bus.fifo) == 0


def test_close_stops_fifo():
    src, bus, _ = make()
    src.open()
    src.close()
    assert bus.regs[r.REG_FIFO_EN] == 0


def test_context_manager_opens_and_closes():
    src, bus, _ = make()
    with src:
        assert bus.regs[r.REG_FIFO_EN] == r.FIFO_EN_ACCEL
    assert bus.regs[r.REG_FIFO_EN] == 0


def test_pipeline_i2c_source_to_features_across_overflow():
    from app.analysis import (
        FeatureParams,
        IncompleteWindowError,
        QualityTracker,
        Windower,
        WindowSpec,
        extract_features,
    )

    src, bus, _ = make(sample_rate_hz=1000.0, accel_range_g=4, dlpf_cfg=0)
    src.open()
    q = QualityTracker(1000.0)
    w = Windower(WindowSpec(64, 0), 1000.0, quality=q)
    params = FeatureParams(band_edges_hz=(0.0, 100.0, 260.0), kurtosis_definition="pearson")

    def tone(n, start):
        t = np.arange(start, start + n)
        x = 0.1 * 8192 * np.sin(2 * np.pi * 125.0 * t / 1000.0)
        z = x + 8192  # 1 g offset
        return np.stack([x, x, z], axis=1).round().astype(np.int16)

    feats = []

    def drain():
        while True:
            blk = src.read_block()
            if len(blk) == 0 and not blk.unknown_loss_before:
                return
            feats.extend(
                extract_features(win, params, sensor=SensorConfig(1000.0, 4, 0, 1, 0x68)) for win in w.push(blk)
            )
            if blk.unknown_loss_before:
                return

    bus.feed_raw(tone(130, 0))
    drain()
    bus.feed_raw(tone(200, 130))  # > 170 samples: FIFO overflows, stream misaligned
    drain()
    bus.feed_raw(tone(140, 0))
    drain()

    assert [(f.session_id, f.window_index, f.complete) for f in feats] == [
        (0, 0, True),
        (0, 1, True),
        (0, 2, False),
        (1, 0, True),
        (1, 1, True),
    ]
    closing = feats[2]
    assert closing.unknown_loss and closing.t_start_s == pytest.approx(128 / 1000.0)
    with pytest.raises(IncompleteWindowError):
        closing.to_model_input()
    for f in (feats[0], feats[1], feats[3], feats[4]):
        d = f.as_dict()
        assert d["x_dominant_frequency"] == pytest.approx(125.0, abs=1000 / 64)
        assert d["x_rms"] == pytest.approx(0.1 / np.sqrt(2), rel=0.02)
        assert np.all(np.isfinite(f.to_model_input()))
    assert feats[3].t_start_s == 0.0  # new session restarts the timeline
    s = q.snapshot()
    assert s.overflow_events == 1 and s.session_breaks == 1 and s.incomplete_windows == 1
