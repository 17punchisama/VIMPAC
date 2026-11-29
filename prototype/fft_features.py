"""FFT-based preprocessing shared by training and inference (XGBoost + 1D-CNN).

Every window of 3-axis velocity (mm/s) becomes one magnitude spectrum per axis.
  * CNN input     : (3, N_BINS) log1p magnitude spectrum
  * XGBoost input : band energies + spectral statistics computed from the same spectrum
"""
import numpy as np
import pandas as pd
from scipy.signal import resample_poly
from fractions import Fraction

FS = 250.0            # common sample rate (Hz) every recording is converted to
WINDOW = 512          # samples per window (~2 s)
STEP = 256
N_BINS = WINDOW // 2 + 1
N_BANDS = 16          # linear bands from 0 Hz to Nyquist
LABELS = ["normal", "abnormal"]
AXES = ("vx_mms", "vy_mms", "vz_mms")


def label_to_class(raw: str) -> int | None:
    """normal* -> 0, still -> skipped, anything else (wear, abnormal, ...) -> 1."""
    s = str(raw).strip().lower()
    if s == "still":
        return None
    return 0 if s.startswith("normal") else 1


def to_common_rate(data: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, float]:
    """Resample (N,3) to FS. Returns (data, original_rate)."""
    rate = (len(t) - 1) / (t[-1] - t[0])
    if abs(rate - FS) <= 0.02 * FS:
        return data, rate
    frac = Fraction(FS / rate).limit_denominator(100)
    return resample_poly(data, frac.numerator, frac.denominator, axis=0), rate


def read_recordings(path: str) -> list[dict]:
    """One recording per sample_id in a CSV (columns timestamp, vx_mms, vy_mms, vz_mms[, sample_id, label])."""
    df = pd.read_csv(path)
    if "sample_id" not in df.columns:
        df["sample_id"] = 0
    out = []
    for sid, g in df.groupby("sample_id", sort=False):
        data, rate = to_common_rate(g[list(AXES)].to_numpy(float), g["timestamp"].to_numpy(float))
        label = label_to_class(g["label"].iloc[0]) if "label" in g.columns else None
        out.append({"name": f"{path}#{sid}", "data": data, "rate": rate, "label": label})
    return out


def windows(data: np.ndarray):
    for s in range(0, len(data) - WINDOW + 1, STEP):
        yield data[s:s + WINDOW]


def spectrum(window: np.ndarray) -> np.ndarray:
    """(WINDOW,3) -> (3,N_BINS) amplitude spectrum in mm/s (DC removed, Hann window)."""
    w = window - window.mean(axis=0)
    mag = np.abs(np.fft.rfft(w * np.hanning(len(w))[:, None], axis=0)) * (2.0 / len(w))
    return mag.T.astype(np.float32)


def cnn_input(spec: np.ndarray) -> np.ndarray:
    return np.log1p(spec).astype(np.float32)


def xgb_input(spec: np.ndarray) -> np.ndarray:
    freqs = np.fft.rfftfreq(WINDOW, 1.0 / FS)
    edges = np.linspace(0, N_BINS, N_BANDS + 1).astype(int)
    feats = []
    for ax in spec:
        e = ax ** 2
        total = e.sum() + 1e-12
        feats += [np.log10(e[a:b].sum() + 1e-12) for a, b in zip(edges[:-1], edges[1:])]
        feats += [np.log10(total), float(freqs[np.argmax(ax)]), float((freqs * e).sum() / total)]
    return np.array(feats, dtype=np.float32)


N_XGB_FEATURES = 3 * (N_BANDS + 3)


def build(recordings: list[dict]):
    """Return X_cnn (n,3,N_BINS), X_xgb (n,F), y (n,), group (n,) from labelled recordings."""
    xc, xg, y, grp = [], [], [], []
    for gi, r in enumerate(recordings):
        for w in windows(r["data"]):
            s = spectrum(w)
            xc.append(cnn_input(s)); xg.append(xgb_input(s)); y.append(r["label"]); grp.append(gi)
    return np.array(xc), np.array(xg), np.array(y), np.array(grp)
