"""FFT features for the XGBoost and 1D-CNN models (numpy only).

Same numbers as prototype/fft_features.py (training side). The constants must match models/meta.json, which
Predictor checks when it loads, so a retrained model with other settings is refused instead of mis-fed.
Input: windows of 3-axis velocity in mm/s at FS Hz.
"""

from __future__ import annotations

import numpy as np

FS = 250.0  # sample rate every model input is converted to
WINDOW = 512  # samples per window (about 2 s)
STEP = 256
N_BINS = WINDOW // 2 + 1
N_BANDS = 16  # linear bands from 0 Hz to Nyquist


def windows(data: np.ndarray) -> list[np.ndarray]:
    return [data[s : s + WINDOW] for s in range(0, len(data) - WINDOW + 1, STEP)]


def spectrum(window: np.ndarray) -> np.ndarray:
    """(WINDOW, 3) -> (3, N_BINS) amplitude spectrum in mm/s (DC removed, Hann window)."""
    w = window - window.mean(axis=0)
    mag = np.abs(np.fft.rfft(w * np.hanning(len(w))[:, None], axis=0)) * (2.0 / len(w))
    return mag.T.astype(np.float32)


def cnn_input(spec: np.ndarray) -> np.ndarray:
    return np.log1p(spec).astype(np.float32)


def xgb_input(spec: np.ndarray) -> np.ndarray:
    freqs = np.fft.rfftfreq(WINDOW, 1.0 / FS)
    edges = np.linspace(0, N_BINS, N_BANDS + 1).astype(int)
    feats: list[float] = []
    for ax in spec:
        e = ax**2
        total = e.sum() + 1e-12
        feats += [float(np.log10(e[a:b].sum() + 1e-12)) for a, b in zip(edges[:-1], edges[1:], strict=True)]
        feats += [float(np.log10(total)), float(freqs[np.argmax(ax)]), float((freqs * e).sum() / total)]
    return np.array(feats, dtype=np.float32)
