import numpy as np
import pytest

from app.analysis.preprocess import (
    PreprocessParams,
    accel_psd,
    estimate_gravity,
    load_noise_profile,
    prepare_accel,
    preprocess,
    resample_fft,
    rotation_to_gravity,
    save_noise_profile,
    to_displacement_um,
    to_dynamic,
)

FS = 1000.0
F0 = 50.0
V_AMP_MMS = 5.0


def sine_accel(seconds=10.0, fs=FS, axis=0):
    t = np.arange(0, seconds, 1.0 / fs)
    a = (V_AMP_MMS / 1000.0) * 2 * np.pi * F0
    acc = np.zeros((len(t), 3))
    acc[:, axis] = a * np.sin(2 * np.pi * F0 * t)
    return t, acc


def test_velocity_amplitude_recovered():
    _, acc = sine_accel()
    t, vel = preprocess(acc, FS)
    assert np.abs(vel[:, 0]).max() == pytest.approx(V_AMP_MMS, rel=0.02)
    assert np.abs(vel[:, 1:]).max() < 1e-6
    assert len(t) == len(acc) - 2 * int(0.5 * FS)


def test_content_outside_band_is_removed():
    t = np.arange(0, 10, 1 / FS)
    acc = np.zeros((len(t), 3))
    acc[:, 0] = np.sin(2 * np.pi * 400.0 * t)  # above band_high_hz
    _, vel = preprocess(acc, FS)
    assert np.abs(vel).max() < 1e-6


def test_rotation_aligns_gravity_with_z_and_removes_it():
    g = np.array([0.5, 0.3, 9.7])
    rot = rotation_to_gravity(g)
    assert rot @ g == pytest.approx([0, 0, np.linalg.norm(g)], abs=1e-9)
    raw = np.tile(g, (100, 1))
    assert np.abs(to_dynamic(raw, rot, rot @ g)).max() < 1e-9


def test_rotation_rejects_non_gravity():
    with pytest.raises(ValueError):
        rotation_to_gravity([0.0, 0.0, 1.0])


def test_prepare_accel_jittered_timestamps_keeps_amplitude():
    rng = np.random.default_rng(0)
    ts = np.arange(0, 9.9, 0.001) + rng.uniform(-2e-4, 2e-4, 9900)
    ts.sort()
    a = (V_AMP_MMS / 1000.0) * 2 * np.pi * F0
    raw = np.column_stack([a * np.sin(2 * np.pi * F0 * ts), 0 * ts, 0 * ts])
    acc, fs = prepare_accel(raw, FS, FS, ts=ts)
    assert fs == FS
    _, vel = preprocess(acc, fs)
    assert np.abs(vel[:, 0]).max() == pytest.approx(V_AMP_MMS, rel=0.05)


@pytest.mark.parametrize("out_rate", [500.0, 250.0, 1500.0])
def test_resample_preserves_in_band_signal(out_rate):
    _, acc = sine_accel(seconds=10.0)
    res, fs = prepare_accel(acc, FS, out_rate)
    assert fs == out_rate
    assert len(res) == pytest.approx(len(acc) * out_rate / FS, abs=1)
    _, vel = preprocess(res, fs)
    assert np.abs(vel[:, 0]).max() == pytest.approx(V_AMP_MMS, rel=0.03)


def test_resample_removes_content_above_new_nyquist():
    t = np.arange(0, 4, 1 / FS)
    x = np.column_stack([np.sin(2 * np.pi * 400.0 * t), 0 * t, 0 * t])
    assert np.abs(resample_fft(x, FS, 250.0)).max() < 1e-9


def test_noise_profile_roundtrip_and_subtraction(tmp_path):
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 0.05, (int(30 * FS), 3))
    path = tmp_path / "np.npz"
    save_noise_profile(path, noise, FS)
    profile = load_noise_profile(path)
    assert sorted(profile) == ["f", "x", "y", "z"]
    f, psd = accel_psd(noise[:, 0], FS)
    assert profile["f"] == pytest.approx(f)
    # pure noise in -> much less velocity out than without the profile
    test_noise = rng.normal(0, 0.05, (int(10 * FS), 3))
    _, raw = preprocess(test_noise, FS)
    _, den = preprocess(test_noise, FS, profile)
    assert np.sqrt(np.mean(den**2)) < 0.5 * np.sqrt(np.mean(raw**2))
    # a real vibration well above the noise survives
    _, sig = sine_accel()
    _, vel = preprocess(sig + rng.normal(0, 0.05, sig.shape), FS, profile)
    assert np.abs(vel[:, 0]).max() == pytest.approx(V_AMP_MMS, rel=0.1)


def test_params_validation():
    with pytest.raises(ValueError):
        PreprocessParams(band_low_hz=100, band_high_hz=50)
    with pytest.raises(ValueError):
        PreprocessParams(band_high_hz=400)  # above the 260 Hz accelerometer bandwidth
    with pytest.raises(ValueError):
        PreprocessParams(trim_sec=-1)


def test_estimate_gravity_rejects_spikes_but_keeps_vibration():
    rng = np.random.default_rng(3)
    n = 3000
    t = np.arange(n) / FS
    g = np.array([0.4, -0.2, 9.79])
    s = g + rng.normal(0, 0.01, (n, 3))
    s[:, 0] += 0.8 * np.sin(2 * np.pi * 25 * t)  # the machine is running while levelling
    clean_mean = s.mean(axis=0)
    spiky = s.copy()
    spiky[::100] += [15.0, -15.0, 15.0]  # I2C glitches / knocks: 1 % of samples
    est, keep = estimate_gravity(spiky)
    assert np.allclose(est, clean_mean, atol=0.02)
    assert np.abs(spiky.mean(axis=0) - clean_mean).max() > 0.1  # a plain mean would be pulled off
    assert keep.sum() == pytest.approx(n * 0.99, abs=2)  # only the spikes were dropped
    est2, keep2 = estimate_gravity(s)
    assert keep2.all() and np.allclose(est2, clean_mean)


def test_displacement_of_a_sine_matches_double_integration():
    _, acc = sine_accel()
    disp = to_displacement_um(acc, FS)[500:-500]
    expected_um = V_AMP_MMS / (2 * np.pi * F0) * 1000.0  # x = v / w
    assert np.ptp(disp[:, 0]) == pytest.approx(2 * expected_um, rel=0.02)
    assert np.abs(disp[:, 1]).max() < 1e-6
