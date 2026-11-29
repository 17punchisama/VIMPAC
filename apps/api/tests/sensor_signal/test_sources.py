import json
import sys
from pathlib import Path

import numpy as np
import pytest

from app.sensor import MockSource, ReplaySource
from app.sensor.synthetic import drop_samples, synthesize

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def drain(src):
    blocks = []
    while (b := src.read_block()) is not None:
        blocks.append(b)
    return blocks


def test_synthesize_is_deterministic():
    a = synthesize("normal", 256, 1000.0, seed=3)
    b = synthesize("normal", 256, 1000.0, seed=3)
    c = synthesize("normal", 256, 1000.0, seed=4)
    np.testing.assert_array_equal(a, b)
    assert not np.array_equal(a, c)


def test_scenarios_have_expected_character():
    n, fs = 2048, 1000.0
    normal = synthesize("normal", n, fs, 1)
    imb = synthesize("imbalance", n, fs, 1)
    noise = synthesize("noise", n, fs, 1)

    def rms(a):
        return np.sqrt(np.mean((a - a.mean(axis=0)) ** 2, axis=0))

    assert rms(imb)[0] > 3 * rms(normal)[0]
    assert rms(noise)[0] > 5 * rms(normal)[0] * 0.1  # broadband, nonzero
    assert normal[:, 2].mean() == pytest.approx(1.0, abs=0.01)  # gravity offset on z


def test_unknown_scenario_rejected():
    with pytest.raises(ValueError):
        MockSource("bogus", 100, 1000.0)


def test_mock_blocks_cover_all_samples_with_continuous_indices():
    blocks = drain(MockSource("normal", 1000, 1000.0, block_size=64))
    assert sum(len(b) for b in blocks) == 1000
    idx = 0
    for b in blocks:
        assert b.start_index == idx and b.lost_before == 0
        idx += len(b)


def test_mock_dropped_samples_advance_index_and_report_gap():
    blocks = drain(MockSource("normal", 1000, 1000.0, block_size=64, gaps=[(200, 30), (500, 5)]))
    assert sum(len(b) for b in blocks) == 1000 - 35
    gapped = [b for b in blocks if b.lost_before]
    assert [(b.start_index, b.lost_before) for b in gapped] == [(230, 30), (505, 5)]
    # delivered data equals the full signal minus the dropped part
    full = synthesize("normal", 1000, 1000.0, 0)
    got = np.concatenate([b.samples for b in blocks])
    np.testing.assert_allclose(got, np.delete(full, list(range(200, 230)) + list(range(500, 505)), axis=0))


def test_drop_samples_rejects_overlap_and_trailing_gap_is_unrepresentable():
    full = np.zeros((100, 3))
    with pytest.raises(ValueError):
        drop_samples(full, [(10, 5), (12, 5)])
    with pytest.raises(ValueError):
        drop_samples(full, [(10, 5), (15, 5)])
    kept, pos, ln = drop_samples(full, [(90, 10)])
    assert len(kept) == 90 and pos == [] and ln == []


@pytest.mark.parametrize("name", ["normal", "imbalance", "noise", "dropped"])
def test_replay_fixtures_load_and_are_labelled_synthetic(name):
    src = ReplaySource(FIXTURES / f"synthetic_{name}.npz")
    assert src.meta["synthetic"] is True
    assert "SYNTHETIC" in src.meta["description"]
    assert src.sample_rate_hz == 1000.0 and src.accel_range_g == 2
    blocks = drain(src)
    assert sum(len(b) for b in blocks) > 4000


def test_replay_dropped_fixture_reports_gaps():
    blocks = drain(ReplaySource(FIXTURES / "synthetic_dropped.npz"))
    assert [(b.start_index, b.lost_before) for b in blocks if b.lost_before] == [(1040, 40), (2507, 7)]


def test_committed_fixtures_match_generator():
    sys.path.insert(0, str(FIXTURES))
    try:
        import generate_fixtures as g
    finally:
        sys.path.remove(str(FIXTURES))
    for name in g.CASES:
        want = g.build(name)
        with np.load(FIXTURES / f"{name}.npz", allow_pickle=False) as got:
            np.testing.assert_allclose(got["samples"], want["samples"], atol=1e-6)
            np.testing.assert_array_equal(got["gap_positions"], want["gap_positions"])
            assert json.loads(str(got["meta_json"]))["synthetic"] is True


def test_replay_rejects_unknown_format(tmp_path):
    p = tmp_path / "bad.npz"
    np.savez(
        p,
        samples=np.zeros((4, 3)),
        sample_rate_hz=1.0,
        accel_range_g=2,
        gap_positions=np.array([], dtype=int),
        gap_lengths=np.array([], dtype=int),
        meta_json=json.dumps({"format_version": 99}),
    )
    with pytest.raises(ValueError):
        ReplaySource(p)
