"""Shared feature extraction for training and prediction (prototype)."""
import numpy as np
import pandas as pd

LABEL_MAP = {"normal": 0, "wear": 1, "abnormal": 1}
CLASS_NAMES = ["normal", "abnormal"]
WINDOW_SIZE = 200
STEP_SIZE = 50


def load_csv(path: str) -> tuple[np.ndarray, float, str | None]:
    """Return (N x 3 matrix, sample_rate_hz, label or None)."""
    df = pd.read_csv(path)
    cols = [c if c in df.columns else c.replace("_mms", "") for c in ("vx_mms", "vy_mms", "vz_mms")]
    data = df[cols].to_numpy(dtype=float)
    dt = np.median(np.diff(df["timestamp"].to_numpy(dtype=float)))
    rate = 1.0 / dt if dt > 0 else 250.0
    label = str(df["label"].iloc[0]).strip().lower() if "label" in df.columns else None
    return data, rate, label


def window_features(window: np.ndarray, sample_rate: float) -> list[float]:
    feats: list[float] = []
    nyq = sample_rate / 2.0
    for i in range(3):
        sig = window[:, i]
        n = len(sig)
        std = np.std(sig)
        rms = np.sqrt(np.mean(sig**2))
        peak = np.max(np.abs(sig))
        spec = np.abs(np.fft.rfft((sig - sig.mean()) * np.hanning(n))) * (2.0 / n)
        freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate)
        e = spec**2
        # bands are fractions of Nyquist so they stay comparable across sample rates
        b1 = e[freqs < 0.16 * nyq].sum()
        b2 = e[(freqs >= 0.16 * nyq) & (freqs < 0.4 * nyq)].sum()
        b3 = e[freqs >= 0.4 * nyq].sum()
        feats += [std, rms, peak, peak / (rms + 1e-8), e.sum(), b1, b2, b3, freqs[np.argmax(spec)]]
    return feats


def windows(data: np.ndarray, size: int = WINDOW_SIZE, step: int = STEP_SIZE):
    for s in range(0, len(data) - size + 1, step):
        yield data[s : s + size]
