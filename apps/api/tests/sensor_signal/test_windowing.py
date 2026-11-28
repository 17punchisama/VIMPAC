import numpy as np
import pytest

from app.analysis import QualityTracker, WindowSpec, Windower
from app.sensor import MockSource, SampleBlock, SessionClock


def run(windower, source):
    out = []
    while (b := source.read_block()) is not None:
        out.extend(windower.push(b))
    return out


def test_spec_validation():
    with pytest.raises(ValueError):
        WindowSpec(1, 0)
    with pytest.raises(ValueError):
        WindowSpec(8, 8)
    assert WindowSpec(8, 2).hop == 6


def test_window_count_indices_and_times():
    spec = WindowSpec(size=128, overlap=64)
    w = Windower(spec, 1000.0)
    wins = run(w, MockSource("normal", 1024, 1000.0, block_size=50))
    assert len(wins) == (1024 - 128) // 64 + 1
    for i, win in enumerate(wins):
        assert win.window_index == i
        assert win.start_sample == i * 64
        # contract: window_index * (size - overlap) / sample_rate
        assert win.t_start_s == pytest.approx(i * 64 / 1000.0, abs=1e-12)
        assert win.complete and win.invalid_samples == 0
        assert win.data.shape == (3, 128)


def test_window_content_matches_source_regardless_of_block_size():
    spec = WindowSpec(64, 16)
    a = run(Windower(spec, 1000.0), MockSource("imbalance", 600, 1000.0, block_size=7, seed=2))
    b = run(Windower(spec, 1000.0), MockSource("imbalance", 600, 1000.0, block_size=200, seed=2))
    assert len(a) == len(b)
    for x, y in zip(a, b):
        np.testing.assert_array_equal(x.data, y.data)


def test_unsynced_by_default_and_synced_with_provider():
    spec = WindowSpec(64, 0)
    win = run(Windower(spec, 1000.0), MockSource("normal", 64, 1000.0))[0]
    assert win.time_synced is False and win.abs_start_utc_s is None
    prov = lambda sid: SessionClock(True, 5000.0)
    wins = run(Windower(spec, 1000.0, prov), MockSource("normal", 128, 1000.0))
    assert wins[1].time_synced and wins[1].abs_start_utc_s == pytest.approx(5000.064)


def test_known_gap_marks_overlapping_windows_incomplete_and_keeps_timing():
    spec = WindowSpec(100, 0)
    # lose 10 samples at full index 250..259 -> only window covering [200,300) is affected
    wins = run(Windower(spec, 1000.0), MockSource("normal", 600, 1000.0, block_size=30, gaps=[(250, 10)]))
    assert [w.complete for w in wins] == [True, True, False, True, True, True]
    bad = wins[2]
    assert bad.invalid_samples == 10 and bad.start_sample == 200
    # later windows keep index-based time: the gap did not shift the timeline
    assert wins[3].t_start_s == pytest.approx(0.3)
    assert len(wins) == 6


def test_gap_spanning_windows_flags_each_touched_window():
    spec = WindowSpec(100, 50)
    wins = run(Windower(spec, 1000.0), MockSource("normal", 600, 1000.0, gaps=[(180, 40)]))
    incomplete = [w.window_index for w in wins if not w.complete]
    # window k covers [50k, 50k+100): touches [180,220) for k = 2,3,4
    assert incomplete == [2, 3, 4]


def test_unknown_loss_starts_new_session_and_discards_partial():
    spec = WindowSpec(50, 0)
    w = Windower(spec, 1000.0)
    out = w.push(SampleBlock(np.ones((120, 3)), 0))
    assert [x.window_index for x in out] == [0, 1] and w.session_id == 0
    out = w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True, overflow=True))
    assert out == [] and w.session_id == 1 and w.session_breaks == 1
    out = w.push(SampleBlock(np.ones((60, 3)), 0))
    assert len(out) == 1
    assert out[0].session_id == 1 and out[0].window_index == 0 and out[0].start_sample == 0
    assert out[0].complete  # the 20 samples before the break were discarded, not mixed in


def test_session_break_resets_clock_via_provider():
    calls = []

    def prov(sid):
        calls.append(sid)
        return SessionClock()

    w = Windower(WindowSpec(10, 0), 100.0, prov)
    w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True))
    assert calls == [0, 1]


def test_huge_known_gap_is_treated_as_session_break():
    w = Windower(WindowSpec(10, 0), 100.0, max_gap_fill_samples=20)
    w.push(SampleBlock(np.ones((10, 3)), 0))
    out = w.push(SampleBlock(np.ones((10, 3)), 1000 + 10, lost_before=1000))
    assert w.session_id == 1 and out[0].window_index == 0 and out[0].complete


def test_inconsistent_start_index_rejected():
    w = Windower(WindowSpec(10, 0), 100.0)
    w.push(SampleBlock(np.ones((5, 3)), 0))
    with pytest.raises(ValueError):
        w.push(SampleBlock(np.ones((5, 3)), 99))


def test_quality_tracker_counts_windows_and_drops():
    spec = WindowSpec(100, 0)
    w = Windower(spec, 1000.0)
    q = QualityTracker(1000.0)
    src = MockSource("normal", 600, 1000.0, block_size=40, gaps=[(250, 10)])
    while (b := src.read_block()) is not None:
        q.record_block(b)
        for win in w.push(b):
            q.record_window(win.complete)
    s = q.snapshot()
    assert s.windows == 6 and s.incomplete_windows == 1
    assert s.lost_samples_known == 10 and s.delivered_samples == 590
    assert s.drop_ratio == pytest.approx(10 / 600)
