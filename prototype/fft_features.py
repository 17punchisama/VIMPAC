"""FFT-based preprocessing shared by training and inference (XGBoost + 1D-CNN).

Every window of 3-axis velocity (mm/s) becomes one magnitude spectrum per axis.
  * CNN input     : (3, N_BINS) log1p magnitude spectrum
  * XGBoost input : band energies + spectral statistics computed from the same spectrum
"""
import os
import sys

import numpy as np
import pandas as pd

# Same resampler as the live path (apps/api/app/live/measurer.py): training and serving must see the same signal.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "apps", "api"))
from app.analysis.preprocess import resample_fft  # noqa: E402

FS = 250.0            # common sample rate (Hz) every recording is converted to
WINDOW = 512          # samples per window (~2 s)
STEP = 256
N_BINS = WINDOW // 2 + 1
N_BANDS = 16          # linear bands from 0 Hz to Nyquist
# The four classes of the dashboard. A model may be trained on a subset (train_all.py records the used classes in
# meta.json); the order here is the class order of a full model.
LABELS = ["normal", "unbalance", "looseness", "others"]
AXES = ("vx_mms", "vy_mms", "vz_mms")


def label_to_class(raw: str) -> int | None:
    """CSV label -> index in LABELS, or None to skip the recording.

    normal*                      -> normal
    unbalance* / imbalance*      -> unbalance
    loose* (looseness, loosening)-> looseness
    still / noise                -> skipped (machine OFF: not a class)
    anything else (wear, abnormal, others, ...) -> others
    """
    s = str(raw).strip().lower()
    if s in ("still", "noise", "noise_profile", "unspecified", ""):
        return None
    if s.startswith("normal"):
        return 0
    if s.startswith(("unbalance", "imbalance")):
        return 1
    if s.startswith("loose"):
        return 2
    return 3


def to_common_rate(data: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, float]:
    """Resample (N,3) to FS. Returns (data, original_rate)."""
    rate = (len(t) - 1) / (t[-1] - t[0])
    if abs(rate - FS) <= 0.02 * FS:
        return data, rate
    return resample_fft(data, rate, FS), rate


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
