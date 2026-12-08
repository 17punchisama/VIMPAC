"""Sensor-independent preprocessing: raw acceleration -> gravity-free, denoised velocity (mm/s).

Chain (numpy only, no hardware):
    estimate_gravity  robust mean of the still/levelling samples (spikes and glitches rejected) -> gravity vector
    to_dynamic      rotate sensor-frame accel to the gravity-aligned frame and remove gravity
    prepare_accel   put the samples on a uniform time grid at the requested rate
    preprocess      noise subtraction (optional) -> frequency-domain integration to velocity -> trim edges

The same functions must run when recording training data and when predicting, otherwise the models see
differently processed signals. Nothing here extends the sensor's limits: the velocity band is clipped to the
accelerometer bandwidth (app.sensor.limits) and to 0.9 x Nyquist, never compensated beyond it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.sensor.limits import ACCEL_BANDWIDTH_HZ_BY_DLPF

GRAVITY_MS2 = 9.80665


@dataclass(frozen=True)
class PreprocessParams:
    band_low_hz: float = 10.0  # below this, integration amplifies drift/noise
    band_high_hz: float = 250.0  # just under the 260 Hz accel bandwidth (DLPF_CFG=0)
    trim_sec: float = 0.5  # removed at both ends: FFT-integration edge artifacts
    noise_oversub: float = 2.0  # noise subtraction strength (1.5 - 3)
    noise_gain_floor: float = 0.05  # smallest gain left on a bin (0.05 = -26 dB)

    def __post_init__(self) -> None:
        if not 0 <= self.band_low_hz < self.band_high_hz:
            raise ValueError("need 0 <= band_low_hz < band_high_hz")
        if self.band_high_hz > ACCEL_BANDWIDTH_HZ_BY_DLPF[0]:
            raise ValueError("band_high_hz above the accelerometer bandwidth would use content that is not real")
        if self.trim_sec < 0:
            raise ValueError("trim_sec must be >= 0")


DEFAULT_PARAMS = PreprocessParams()


# ---------------- orientation ----------------
def rotation_to_gravity(gvec: np.ndarray) -> np.ndarray:
    """Rotation R with R @ normalised(gvec) == [0, 0, 1]."""
    v = np.asarray(gvec, dtype=float)
    if np.linalg.norm(v) < 0.5 * GRAVITY_MS2:
        raise ValueError("implausible gravity magnitude")
    a, b = v / np.linalg.norm(v), np.array([0.0, 0.0, 1.0])
    cross, c = np.cross(a, b), float(a @ b)
    s = np.linalg.norm(cross)
    if s < 1e-10:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    k = np.array([[0, -cross[2], cross[1]], [cross[2], 0, -cross[0]], [-cross[1], cross[0], 0]])
    return np.eye(3) + k + (k @ k) * ((1.0 - c) / (s * s))


GRAVITY_MAD_K = 4.0  # samples further than this many robust sigmas from the median are rejected while levelling
GRAVITY_MIN_TOL_MS2 = 0.05  # never reject closer than this (a very still sensor has a tiny MAD)
GRAVITY_MIN_KEEP = 0.5  # below this kept fraction the rejection is not trusted and every sample is used


def estimate_gravity(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Noise-robust gravity vector from levelling samples (n, 3) in m/s^2 -> (mean of kept samples, kept mask).

    A plain mean is pulled off by I2C glitches (corrupt words), knocks and other spikes. Samples whose distance
    from the per-axis median exceeds GRAVITY_MAD_K robust sigmas (1.4826 x MAD) on any axis are dropped, then
    the rest are averaged; averaging over whole seconds also cancels the machine's own (zero-mean) vibration.
    A sine of amplitude A has 1.4826 x MAD of about 1.05 A, so ordinary vibration is never rejected, only spikes.
    """
    s = np.asarray(samples, dtype=float)
    med = np.median(s, axis=0)
    dev = np.abs(s - med)
    tol = np.maximum(GRAVITY_MAD_K * 1.4826 * np.median(dev, axis=0), GRAVITY_MIN_TOL_MS2)
    keep = np.all(dev <= tol, axis=1)
    if keep.sum() < GRAVITY_MIN_KEEP * len(s):
        keep = np.ones(len(s), dtype=bool)
    return s[keep].mean(axis=0), keep


def to_dynamic(raw: np.ndarray, rotation: np.ndarray, world_gravity: np.ndarray) -> np.ndarray:
    """Sensor-frame accel (n, 3) -> gravity-free accel in the calibrated frame."""
    return raw @ rotation.T - world_gravity


# ---------------- time base ----------------
def uniformize(ts: np.ndarray, acc: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """Linearly interpolate irregular samples (timestamps ts, s) onto a uniform grid at fs Hz."""
    t = np.arange(0.0, ts[-1], 1.0 / fs)
    return t, np.column_stack([np.interp(t, ts, acc[:, i]) for i in range(acc.shape[1])])


def resample_fft(acc: np.ndarray, in_rate: float, out_rate: float) -> np.ndarray:
    """Band-limited resampling by spectrum crop / zero-pad. Content above the new Nyquist is removed
    (brick-wall anti-alias); the ends assume periodicity, which preprocess() hides by trimming."""
    n = len(acc)
    n_out = int(round(n * out_rate / in_rate))
    spec = np.fft.rfft(acc, axis=0)
    out = np.zeros((n_out // 2 + 1, acc.shape[1]), dtype=complex)
    k = min(len(spec), len(out))
    out[:k] = spec[:k]
    if n_out % 2 == 0 and k == len(out):
        out[-1] = 0.0  # new Nyquist bin is ambiguous when decimating
    return np.fft.irfft(out, n=n_out, axis=0) * (n_out / n)


def prepare_accel(
    acc: np.ndarray, sensor_rate: float, out_rate: float, ts: np.ndarray | None = None
) -> tuple[np.ndarray, float]:
    """Return (acc on a uniform grid at out_rate, out_rate).

    ts given: samples were taken at irregular times (software polling) -> interpolate onto the grid.
    ts None : samples are uniform at sensor_rate (FIFO / recorded) -> resample only if the rates differ.
    """
    if ts is not None:
        return uniformize(ts, acc, out_rate)[1], out_rate
    if out_rate != sensor_rate:
        return resample_fft(acc, sensor_rate, out_rate), out_rate
    return acc, sensor_rate


# ---------------- noise profile ----------------
def accel_psd(x: np.ndarray, fs: float, seg_sec: float = 2.0) -> tuple[np.ndarray, np.ndarray]:
    """Averaged one-sided power spectral density of one acceleration axis (Welch, 50 % overlap)."""
    seg = int(seg_sec * fs)
    if len(x) < seg:
        raise ValueError("record too short for a noise profile (use >= 20 s)")
    w = np.hanning(seg)
    u = np.sum(w**2)
    ps = [
        np.abs(np.fft.rfft((x[s : s + seg] - x[s : s + seg].mean()) * w)) ** 2 / (fs * u)
        for s in range(0, len(x) - seg + 1, seg // 2)
    ]
    psd = np.mean(ps, axis=0)
    psd[1:-1] *= 2.0
    return np.fft.rfftfreq(seg, 1.0 / fs), psd


def save_noise_profile(path: str | Path, acc: np.ndarray, fs: float) -> None:
    """Record with the machine OFF; stores per-axis PSD as keys f, x, y, z."""
    f, px = accel_psd(acc[:, 0], fs)
    np.savez(path, f=f, x=px, y=accel_psd(acc[:, 1], fs)[1], z=accel_psd(acc[:, 2], fs)[1])


def load_noise_profile(path: str | Path) -> dict[str, np.ndarray]:
    with np.load(path) as d:
        return {k: d[k] for k in d.files}


def subtract_noise(
    x: np.ndarray, fs: float, f_prof: np.ndarray, psd_prof: np.ndarray, params: PreprocessParams = DEFAULT_PARAMS
) -> np.ndarray:
    """Spectral subtraction: bins that look like pure sensor noise are suppressed, clearly stronger ones kept."""
    n = len(x)
    spec = np.fft.rfft(x - x.mean())
    f = np.fft.rfftfreq(n, 1.0 / fs)
    psd = np.abs(spec) ** 2 / (fs * n)
    psd[1:-1] *= 2.0
    noise = np.interp(f, f_prof, psd_prof)
    gain = np.sqrt(np.maximum(1.0 - params.noise_oversub * noise / np.maximum(psd, 1e-20), params.noise_gain_floor**2))
    return np.fft.irfft(spec * gain, n=n)


# ---------------- velocity / displacement ----------------
def integrate_band(x: np.ndarray, fs: float, times: int, params: PreprocessParams = DEFAULT_PARAMS) -> np.ndarray:
    """Integrate (n, k) `times` times in the frequency domain, keeping only the valid band (no DC drift)."""
    n = len(x)
    spec = np.fft.rfft(x - x.mean(axis=0), axis=0)
    f = np.fft.rfftfreq(n, 1.0 / fs)
    mask = (f >= params.band_low_hz) & (f <= min(params.band_high_hz, 0.9 * fs / 2))
    out = np.zeros_like(spec)
    out[mask] = spec[mask] / ((1j * 2 * np.pi * f[mask]) ** times)[:, None]
    return np.fft.irfft(out, n=n, axis=0)


def to_velocity_mms(acc: np.ndarray, fs: float, params: PreprocessParams = DEFAULT_PARAMS) -> np.ndarray:
    """Frequency-domain integration of accel (n, 3) m/s^2 -> velocity mm/s, band-limited."""
    return integrate_band(acc, fs, 1, params) * 1000.0


def to_displacement_um(acc: np.ndarray, fs: float, params: PreprocessParams = DEFAULT_PARAMS) -> np.ndarray:
    """Double frequency-domain integration of accel (n, 3) m/s^2 -> displacement in micrometres, band-limited.

    Only the band >= band_low_hz is kept: below it the double integration (1/f^2) would turn sensor noise and
    drift into huge, unreal displacement. Slow movements of the machine are therefore not part of this value.
    """
    return integrate_band(acc, fs, 2, params) * 1e6


def denoise(
    acc: np.ndarray, fs: float, profile: dict[str, np.ndarray] | None, params: PreprocessParams = DEFAULT_PARAMS
) -> np.ndarray:
    """Spectral subtraction of the recorded noise profile on every axis; unchanged when there is no profile."""
    if profile is None:
        return acc
    return np.column_stack(
        [subtract_noise(acc[:, i], fs, profile["f"], profile[k], params) for i, k in enumerate("xyz")]
    )


def trim_edges(x: np.ndarray, fs: float, params: PreprocessParams = DEFAULT_PARAMS) -> np.ndarray:
    trim = int(params.trim_sec * fs)
    return x[trim : len(x) - trim]


def preprocess(
    acc: np.ndarray,
    fs: float,
    profile: dict[str, np.ndarray] | None = None,
    params: PreprocessParams = DEFAULT_PARAMS,
) -> tuple[np.ndarray, np.ndarray]:
    """Uniform accel (n, 3) -> (timestamps s, velocity mm/s (m, 3)) after optional denoise and edge trim."""
    vel = trim_edges(to_velocity_mms(denoise(acc, fs, profile, params), fs, params), fs, params)
    return np.arange(len(vel)) / fs, vel
