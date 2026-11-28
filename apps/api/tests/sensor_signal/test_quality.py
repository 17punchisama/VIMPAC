import numpy as np
import pytest

from app.analysis import QualityTracker, estimate_rate
from app.sensor import SampleBlock


def blk(n, start, t, **kw):
    return SampleBlock(np.zeros((n, 3)), start, host_monotonic_s=t, **kw)


def test_estimate_rate_exact_line():
    pos = np.arange(1, 21) * 50
    t = pos / 1000.0 + 3.0
    e = estimate_rate(pos, t, 1000.0)
    assert e.effective_rate_hz == pytest.approx(1000.0, rel=1e-12)
    assert e.deviation_ppm == pytest.approx(0.0, abs=1e-6)
    assert e.jitter_rms_s < 1e-12


def test_estimate_rate_offset_clock_and_jitter():
    pos = np.arange(1, 101) * 50
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 0.002, len(pos))
    t = pos / 1002.0 + noise  # actual rate 1002 Hz, 2 ms timing noise
    e = estimate_rate(pos, t, 1000.0)
    assert e.effective_rate_hz == pytest.approx(1002.0, rel=1e-3)
    assert e.deviation_ppm == pytest.approx(2000.0, abs=300.0)
    assert e.jitter_rms_s == pytest.approx(0.002, rel=0.3)
    assert e.jitter_peak_s >= e.jitter_rms_s


def test_estimate_rate_needs_enough_points():
    with pytest.raises(ValueError):
        estimate_rate(np.array([1, 2]), np.array([0.0, 1.0]), 1000.0)
    with pytest.raises(ValueError):
        estimate_rate(np.array([5, 5, 5]), np.array([0.0, 1.0, 2.0]), 1000.0)


def test_tracker_rate_includes_known_gaps_in_position():
    q = QualityTracker(1000.0)
    idx, t = 0, 0.0
    for i in range(10):
        lost = 20 if i == 5 else 0
        idx += lost
        t += (50 + lost) / 1000.0  # gap consumed sensor time too
        q.record_block(blk(50, idx, t, lost_before=lost))
        idx += 50
    s = q.snapshot()
    assert s.rate is not None and s.rate.effective_rate_hz == pytest.approx(1000.0, rel=1e-9)
    assert s.lost_samples_known == 20 and s.delivered_samples == 500
    assert s.drop_ratio == pytest.approx(20 / 520)


def test_tracker_unknown_loss_and_overflow_counted_and_fit_restarts():
    q = QualityTracker(1000.0)
    for i in range(4):
        q.record_block(blk(50, i * 50, i * 0.05))
    q.record_block(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True, overflow=True, host_monotonic_s=9.0))
    s = q.snapshot()
    assert (
        s.overflow_events == 1 and s.unknown_loss_events == 1 and s.session_breaks == 0
    )  # Windower owns session breaks
    assert s.rate is None  # fit cleared; not enough points in the new session
    for i in range(3):
        q.record_block(blk(50, i * 50, 10.0 + i * 0.05))
    assert q.snapshot().rate.effective_rate_hz == pytest.approx(1000.0, rel=1e-9)


def test_tracker_without_timestamps_has_no_rate():
    q = QualityTracker(1000.0)
    for i in range(5):
        q.record_block(SampleBlock(np.zeros((10, 3)), i * 10))
    s = q.snapshot()
    assert s.rate is None and s.drop_ratio == 0.0 and s.delivered_samples == 50


def test_empty_tracker():
    s = QualityTracker(1000.0).snapshot()
    assert s.drop_ratio == 0.0 and s.blocks == 0


def test_rate_suspect_flag_needs_tolerance_and_detects_slow_clock():
    def run(tol, actual_hz):
        q = QualityTracker(1000.0, rate_tolerance_ppm=tol)
        for i in range(1, 30):
            q.record_block(blk(50, (i - 1) * 50, i * 50 / actual_hz))
        return q.snapshot().rate_suspect

    assert run(None, 900.0) is None
    assert run(5000.0, 900.0) is True  # e.g. silent loss: fewer samples arrive per second than nominal
    assert run(5000.0, 1000.0) is False
