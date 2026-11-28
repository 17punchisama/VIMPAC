import dataclasses

import numpy as np
import pytest

from app.analysis import FeatureParams, IncompleteWindowError, Windower, WindowSpec, extract_features, feature_order
from app.analysis.spectrum import compute_spectrum, hann, remove_dc
from app.analysis.windowing import Window
from app.sensor import MockSource, ReplaySource, SensorConfig

from .test_sources import FIXTURES

FS = 1000.0
N = 512
BIN = FS / N  # 1.953125 Hz
EDGES = (0.0, 50.0, 100.0, 150.0, 260.0)


def fx(window, p, sensor=None):
    return extract_features(window, p, sensor=sensor)


def params(**kw):
    base = dict(band_edges_hz=EDGES, kurtosis_definition="pearson")
    base.update(kw)
    return FeatureParams(**base)


def win(data, complete=True, fs=FS):
    return Window(
        data=np.asarray(data, dtype=float),
        session_id=0,
        window_index=3,
        start_sample=3 * data.shape[1],
        sample_rate_hz=fs,
        t_start_s=3 * data.shape[1] / fs,
        complete=complete,
        invalid_samples=0 if complete else 5,
        time_synced=False,
        abs_start_utc_s=None,
    )


def tone(amp, bin_k, offset=0.0, phase=0.0):
    t = np.arange(N)
    return offset + amp * np.sin(2 * np.pi * bin_k * t / N + phase)


def test_hann_values():
    w = hann(8)
    np.testing.assert_allclose(w[0], 0.0, atol=1e-15)
    np.testing.assert_allclose(w[4], 1.0, atol=1e-15)
    np.testing.assert_allclose(w.mean(), 0.5, atol=1e-12)
    ws = hann(8, symmetric=True)
    np.testing.assert_allclose(ws[0], 0.0, atol=1e-15)
    np.testing.assert_allclose(ws, ws[::-1], atol=1e-12)
    assert not np.allclose(w, ws)
    k = np.arange(64)  # closed-form cross-check
    np.testing.assert_allclose(hann(64), np.sin(np.pi * k / 64) ** 2, atol=1e-12)
    np.testing.assert_allclose(hann(64, True), np.sin(np.pi * k / 63) ** 2, atol=1e-12)


def test_remove_dc():
    x = np.array([[1.0, 2.0, 3.0], [10.0, 10.0, 10.0]])
    np.testing.assert_allclose(remove_dc(x), [[-1, 0, 1], [0, 0, 0]])


def test_spectrum_hann_peak_and_scaling():
    k, amp = 64, 0.3
    x = remove_dc(np.stack([tone(amp, k)] * 3))
    s = compute_spectrum(x, FS)
    assert s.freqs_hz[k] == pytest.approx(k * BIN)
    np.testing.assert_allclose(s.magnitude[0, k], amp * N / 4, rtol=1e-9)  # Hann coherent gain 0.5
    np.testing.assert_allclose(s.magnitude[0, k + 1], amp * N / 8, rtol=1e-9)
    sc = compute_spectrum(x, FS, scaling="coherent_gain")
    np.testing.assert_allclose(sc.magnitude[0, k], amp * N / 2, rtol=1e-9)
    with pytest.raises(ValueError):
        compute_spectrum(x, FS, scaling="bogus")  # type: ignore[arg-type]


def test_feature_order_and_count():
    p = params()
    names = feature_order(p)
    assert len(names) == 3 * (5 + 4)
    assert names[:9] == [
        "x_rms",
        "x_peak",
        "x_crest_factor",
        "x_kurtosis",
        "x_dominant_frequency",
        "x_band_energy_0",
        "x_band_energy_1",
        "x_band_energy_2",
        "x_band_energy_3",
    ]
    assert names[9].startswith("y_") and names[18].startswith("z_") and names[-1] == "z_band_energy_3"
    assert fx(win(np.stack([tone(0.1, 10)] * 3)), p).names == tuple(names)


def test_sine_features_match_theory():
    k, amp, off = 64, 0.3, 0.7  # 125 Hz, bin-centred, with a DC offset that must be removed
    data = np.stack([tone(amp, k, off), tone(amp / 2, 32, 1.0), tone(amp * 2, 100)])
    fv = fx(win(data), params()).as_dict()
    assert fv["x_rms"] == pytest.approx(amp / np.sqrt(2), rel=1e-9)
    assert fv["x_peak"] == pytest.approx(amp, rel=1e-3)  # sampled peak slightly under amp
    assert fv["x_crest_factor"] == pytest.approx(np.sqrt(2), rel=1e-3)
    assert fv["x_kurtosis"] == pytest.approx(1.5, rel=1e-3)  # Pearson kurtosis of a sine
    assert fv["x_dominant_frequency"] == pytest.approx(k * BIN)
    assert fv["y_dominant_frequency"] == pytest.approx(32 * BIN)
    assert fv["z_dominant_frequency"] == pytest.approx(100 * BIN)
    # band energy: [100,150) holds bins 52..76 -> main lobe k-1..k+1 = (AN)^2 * (1/32 + 1/16 + 1/32)
    total = (amp * N) ** 2 * (1 / 64 + 1 / 16 + 1 / 64)
    assert fv["x_band_energy_2"] == pytest.approx(total, rel=1e-6)
    assert fv["x_band_energy_0"] + fv["x_band_energy_1"] < 1e-12 * total
    assert fv["x_band_energy_3"] < 1e-12 * total


def test_kurtosis_definitions_differ_by_three():
    rng = np.random.default_rng(0)
    data = rng.normal(size=(3, N))
    p = fx(win(data), params(kurtosis_definition="pearson")).as_dict()["x_kurtosis"]
    e = fx(win(data), params(kurtosis_definition="excess")).as_dict()["x_kurtosis"]
    assert p - e == pytest.approx(3.0, abs=1e-12)
    assert p == pytest.approx(3.0, abs=0.5)  # Gaussian
    ref = np.mean((data[0] - data[0].mean()) ** 4) / np.var(data[0]) ** 2
    assert p == pytest.approx(ref, rel=1e-12)


def test_time_domain_features_use_unwindowed_signal():
    # an impulse near the window edge: Hann would crush it, time-domain peak must not be affected
    x = np.zeros(N)
    x[1] = 1.0
    fv = fx(win(np.stack([x] * 3)), params()).as_dict()
    mean = 1.0 / N
    assert fv["x_peak"] == pytest.approx(1.0 - mean, rel=1e-12)
    assert fv["x_rms"] == pytest.approx(np.sqrt(np.mean((x - mean) ** 2)), rel=1e-12)


def test_degenerate_constant_signal_uses_named_value():
    data = np.full((3, N), 0.5)
    fv = fx(win(data), params(degenerate_value=-1.0)).as_dict()
    assert fv["x_rms"] == 0.0 and fv["x_peak"] == 0.0
    assert fv["x_crest_factor"] == -1.0 and fv["x_kurtosis"] == -1.0 and fv["x_dominant_frequency"] == -1.0
    assert all(np.isfinite(list(fv.values())))


def test_dominant_frequency_excludes_dc_bin():
    # tiny tone on a large offset: after DC removal bin 0 is ~0, dominant must be the tone
    fv = fx(win(np.stack([tone(0.001, 20, 5.0)] * 3)), params()).as_dict()
    assert fv["x_dominant_frequency"] == pytest.approx(20 * BIN)


def test_incomplete_window_flagged_and_refused_for_model():
    fv = fx(win(np.stack([tone(0.1, 10)] * 3), complete=False), params())
    assert fv.complete is False and fv.model_eligible is False
    with pytest.raises(IncompleteWindowError):
        fv.to_model_input()
    with pytest.raises(IncompleteWindowError):
        _ = fv.values
    with pytest.raises(IncompleteWindowError):
        fv.as_dict()
    assert fv.diagnostic_values.shape == (27,)
    ok = fx(win(np.stack([tone(0.1, 10)] * 3)), params())
    assert ok.to_model_input().shape == (27,)


def test_band_edge_above_nyquist_rejected():
    with pytest.raises(ValueError):
        fx(win(np.stack([tone(0.1, 10)] * 3)), params(band_edges_hz=(0.0, 600.0)))


def test_params_validation_and_no_defaults_for_tbd_items():
    with pytest.raises(ValueError):
        FeatureParams(band_edges_hz=(10.0,), kurtosis_definition="pearson")
    with pytest.raises(ValueError):
        FeatureParams(band_edges_hz=(0.0, 10.0, 10.0), kurtosis_definition="pearson")
    with pytest.raises(ValueError):
        FeatureParams(band_edges_hz=(0.0, 10.0), kurtosis_definition="bogus")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        FeatureParams()  # type: ignore[call-arg]


def test_reliable_range_adds_warnings_but_does_not_change_values():
    cfg = SensorConfig(sample_rate_hz=1000.0, accel_range_g=2, dlpf_cfg=3, i2c_bus=1, i2c_address=0x68)  # bw 44 Hz
    t = np.arange(512)
    w = win(np.stack([np.sin(2 * np.pi * 0.1 * t)] * 3))  # 100 Hz, above the 44 Hz bandwidth
    p = params(band_edges_hz=(0.0, 44.0, 500.0))
    plain = fx(w, p)
    flagged = fx(w, p, sensor=cfg)
    np.testing.assert_array_equal(plain.values, flagged.values)
    assert flagged.reliable_max_hz == 44.0 and flagged.alias_risk is False
    assert sum("above reliable range" in m for m in flagged.warnings) == 3 + 1  # 3 axes + band edge
    assert plain.alias_risk is None and any("not assessed" in m for m in plain.warnings)


def test_sensor_argument_is_required_and_must_match_window():
    w = win(np.stack([tone(0.1, 10)] * 3))
    with pytest.raises(TypeError):
        extract_features(w, params())  # type: ignore[call-arg]
    cfg = SensorConfig(sample_rate_hz=500.0, accel_range_g=2, dlpf_cfg=0, i2c_bus=1, i2c_address=0x68)
    with pytest.raises(ValueError):
        fx(w, params(), sensor=cfg)  # window is 1000 Hz


def test_end_to_end_replay_imbalance_vs_normal():
    spec = WindowSpec(512, 256)
    p = params(band_edges_hz=(0.0, 40.0, 60.0, 260.0))

    def mean_features(name):
        vecs = []
        src = ReplaySource(FIXTURES / f"synthetic_{name}.npz")
        w = Windower(spec, src.sample_rate_hz)
        while (b := src.read_block()) is not None:
            vecs += [fx(x, p).as_dict() for x in w.push(b)]
        assert vecs
        return {k: np.mean([v[k] for v in vecs]) for k in vecs[0]}

    normal, imb = mean_features("normal"), mean_features("imbalance")
    assert normal["x_dominant_frequency"] == pytest.approx(25.0, abs=BIN)
    assert imb["x_dominant_frequency"] == pytest.approx(25.0, abs=BIN)
    assert imb["x_rms"] > 3 * normal["x_rms"]
    assert imb["x_band_energy_1"] > 10 * normal["x_band_energy_1"]  # 2x harmonic lands in 40..60 Hz


def test_deterministic_repeat():
    spec = WindowSpec(256, 0)
    p = params(band_edges_hz=(0.0, 100.0, 260.0))

    def go():
        src = MockSource("imbalance", 1024, FS, seed=9)
        w = Windower(spec, FS)
        out = []
        while (b := src.read_block()) is not None:
            out += [fx(x, p).values for x in w.push(b)]
        return np.array(out)

    np.testing.assert_array_equal(go(), go())


def test_feature_vector_is_frozen():
    fv = fx(win(np.stack([tone(0.1, 10)] * 3)), params())
    with pytest.raises(dataclasses.FrozenInstanceError):
        fv.complete = False  # type: ignore[misc]


def test_alias_prone_setup_always_carries_warning():
    from app.sensor.limits import alias_risk

    assert alias_risk(200.0, 0) is True  # bandwidth 260 Hz > Nyquist 100 Hz
    assert alias_risk(1000.0, 0) is False
    assert alias_risk(100.0, 3) is False  # 44 Hz < 50 Hz
    cfg = SensorConfig(sample_rate_hz=200.0, accel_range_g=2, dlpf_cfg=0, i2c_bus=1, i2c_address=0x68)
    # 150 Hz tone sampled at 200 Hz appears at 50 Hz: only the warning tells the user it may be folded
    t = np.arange(512)
    w = win(np.stack([np.sin(2 * np.pi * 150.0 * t / 200.0)] * 3), fs=200.0)
    fv = fx(w, params(band_edges_hz=(0.0, 50.0, 100.0)), sensor=cfg)
    assert fv.as_dict()["x_dominant_frequency"] == pytest.approx(50.0, abs=0.4)
    assert fv.alias_risk is True and any("aliasing possible" in m for m in fv.warnings)


def test_asdict_and_repr_do_not_expose_incomplete_values():
    fv = fx(win(np.stack([tone(0.1, 10)] * 3), complete=False), params())
    assert "values hidden" in repr(fv)
    assert not isinstance(dataclasses.asdict(fv)["_values"], np.ndarray)
