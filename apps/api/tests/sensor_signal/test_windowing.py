import numpy as np
import pytest

from app.analysis import QualityTracker, Windower, WindowSpec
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
    for x, y in zip(a, b, strict=True):
        np.testing.assert_array_equal(x.data, y.data)


def test_unsynced_by_default_and_synced_with_provider():
    spec = WindowSpec(64, 0)
    win = run(Windower(spec, 1000.0), MockSource("normal", 64, 1000.0))[0]
    assert win.time_synced is False and win.abs_start_utc_s is None

    def prov(sid):
        return SessionClock(True, 5000.0)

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


def test_unknown_loss_emits_flagged_closing_window_then_new_session():
    spec = WindowSpec(50, 0)
    w = Windower(spec, 1000.0)
    out = w.push(SampleBlock(np.ones((120, 3)), 0))
    assert [x.window_index for x in out] == [0, 1] and w.session_id == 0
    out = w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True, overflow=True))
    # the 20 buffered samples are NOT silently dropped: they leave a flagged complete=0 window
    assert len(out) == 1 and w.session_id == 1 and w.session_breaks == 1
    c = out[0]
    assert (c.session_id, c.window_index, c.start_sample) == (0, 2, 100)
    assert not c.complete and c.unknown_loss and c.invalid_samples == 30
    assert c.t_start_s == pytest.approx(0.1)
    np.testing.assert_array_equal(c.data[:, :20], 1.0)
    np.testing.assert_array_equal(c.data[:, 20:], 0.0)
    out = w.push(SampleBlock(np.ones((60, 3)), 0))
    assert len(out) == 1
    assert out[0].session_id == 1 and out[0].window_index == 0 and out[0].complete


def test_unknown_loss_with_overlap_still_flags():
    w = Windower(WindowSpec(50, 25), 1000.0)
    w.push(SampleBlock(np.ones((50, 3)), 0))  # window 0 emitted, 25 overlap samples retained
    out = w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True))
    assert len(out) == 1 and not out[0].complete and out[0].window_index == 1


def test_loss_before_any_sample_does_not_create_empty_sessions():
    w = Windower(WindowSpec(10, 0), 100.0)
    for _ in range(3):
        assert w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True)) == []
    assert w.session_id == 0 and w.session_breaks == 0


def test_session_window_keys_are_unique_across_losses():
    """Maps to UNIQUE(session_id, window_index) in contracts/db-schema.sql."""
    w = Windower(WindowSpec(20, 10), 1000.0)
    keys = []
    for _ in range(5):
        out = w.push(SampleBlock(np.ones((45, 3)), 0))
        keys += [(x.session_id, x.window_index) for x in out]
        out = w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True))
        keys += [(x.session_id, x.window_index) for x in out]
    assert len(keys) == len(set(keys)) and w.session_id == 5


def test_nonzero_start_index_after_unknown_loss_rejected():
    w = Windower(WindowSpec(10, 0), 100.0)
    w.push(SampleBlock(np.ones((5, 3)), 0))
    with pytest.raises(ValueError):
        w.push(SampleBlock(np.ones((5, 3)), 77, unknown_loss_before=True))


def test_session_break_resets_clock_via_provider():
    calls = []

    def prov(sid):
        calls.append(sid)
        return SessionClock()

    w = Windower(WindowSpec(10, 0), 100.0, prov)
    w.push(SampleBlock(np.ones((3, 3)), 0))
    w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True))
    assert calls == [0, 1]


def test_huge_known_gap_is_treated_as_session_break():
    w = Windower(WindowSpec(10, 0), 100.0, max_gap_fill_samples=20)
    w.push(SampleBlock(np.ones((10, 3)), 0))
    out = w.push(SampleBlock(np.ones((10, 3)), 1000 + 10, lost_before=1000))
    assert w.session_id == 1 and w.session_breaks == 1
    assert out[0].session_id == 0 and not out[0].complete and not out[0].unknown_loss
    assert out[1].session_id == 1 and out[1].window_index == 0 and out[1].complete


def test_inconsistent_start_index_rejected():
    w = Windower(WindowSpec(10, 0), 100.0)
    w.push(SampleBlock(np.ones((5, 3)), 0))
    with pytest.raises(ValueError):
        w.push(SampleBlock(np.ones((5, 3)), 99))


def test_quality_tracker_counts_windows_and_drops():
    q = QualityTracker(1000.0)
    w = Windower(WindowSpec(100, 0), 1000.0, quality=q)
    src = MockSource("normal", 600, 1000.0, block_size=40, gaps=[(250, 10)])
    while (b := src.read_block()) is not None:
        w.push(b)
    s = q.snapshot()
    assert s.windows == 6 and s.incomplete_windows == 1
    assert s.lost_samples_known == 10 and s.delivered_samples == 590
    assert s.drop_ratio == pytest.approx(10 / 600)
    assert s.session_breaks == 0


def test_session_break_counters_agree_for_both_break_kinds():
    q = QualityTracker(1000.0)
    w = Windower(WindowSpec(10, 0), 1000.0, max_gap_fill_samples=20, quality=q)
    w.push(SampleBlock(np.ones((12, 3)), 0))
    w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True, overflow=True))
    w.push(SampleBlock(np.ones((12, 3)), 0))
    w.push(SampleBlock(np.ones((12, 3)), 500 + 12 + 12, lost_before=500))
    s = q.snapshot()
    assert w.session_breaks == s.session_breaks == 2
    assert s.unknown_loss_events == 1 and s.incomplete_windows == 2


def test_blocks_after_known_gap_break_continue_in_new_session():
    w = Windower(WindowSpec(8, 4), 100.0, max_gap_fill_samples=5)
    a = w.push(SampleBlock(np.ones((10, 3)), 0))
    b = w.push(SampleBlock(np.ones((10, 3)), 60, lost_before=50))  # source index keeps counting
    c = w.push(SampleBlock(np.ones((10, 3)), 70))
    d = w.push(SampleBlock(np.ones((10, 3)), 80))
    assert [x.window_index for x in a] == [0]
    assert b[0].session_id == 0 and not b[0].complete  # closing window of session 0
    new = b[1:] + c + d  # 30 samples in session 1, size 8, hop 4 -> 6 windows
    assert [(x.session_id, x.window_index, x.start_sample) for x in new] == [(1, i, 4 * i) for i in range(6)]
    assert all(x.complete for x in b[1:] + c + d)
    assert w.session_breaks == 1
    with pytest.raises(ValueError):  # continuity is still enforced inside the new session
        w.push(SampleBlock(np.ones((10, 3)), 999))


def test_blocks_after_unknown_loss_continue_in_new_session():
    w = Windower(WindowSpec(8, 4), 100.0)
    w.push(SampleBlock(np.ones((10, 3)), 0))
    closing = w.push(SampleBlock(np.empty((0, 3)), 0, unknown_loss_before=True, overflow=True))
    assert len(closing) == 1 and closing[0].unknown_loss
    got = []
    start = 0
    for _ in range(3):
        got += w.push(SampleBlock(np.ones((10, 3)), start))
        start += 10
    assert [(x.session_id, x.window_index) for x in got] == [(1, i) for i in range(len(got))]
    assert len(got) == 6 and all(x.complete for x in got)
    # a gap inside the new session still lines up with session indices
    got = w.push(SampleBlock(np.ones((10, 3)), 30 + 3, lost_before=3))
    assert any(not x.complete for x in got)


def test_second_gap_after_known_gap_break_uses_rebased_indices():
    w = Windower(WindowSpec(8, 0), 100.0, max_gap_fill_samples=5)
    w.push(SampleBlock(np.ones((8, 3)), 0))
    w.push(SampleBlock(np.ones((8, 3)), 108, lost_before=100))  # break, offset = 108
    out = w.push(SampleBlock(np.ones((8, 3)), 118, lost_before=2))  # small gap, source idx 108+8+2
    assert len(out) == 1 and not out[0].complete and out[0].invalid_samples == 2
    assert (out[0].session_id, out[0].window_index, out[0].start_sample) == (1, 1, 8)
