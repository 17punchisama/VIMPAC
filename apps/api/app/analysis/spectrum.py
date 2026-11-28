"""DC removal, Hann window and one-sided FFT spectrum (numpy only)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

SpectrumScaling = Literal["none", "coherent_gain"]


def remove_dc(data: np.ndarray) -> np.ndarray:
    """Subtract the per-axis mean of the window. data shape (axes, n)."""
    return data - data.mean(axis=-1, keepdims=True)


def hann(n: int, symmetric: bool = False) -> np.ndarray:
    """Hann window. contracts/features.md only says "Hann", so periodic vs symmetric is a named parameter.

    periodic (symmetric=False): 0.5 - 0.5 cos(2 pi k / n), the DFT-oriented form (scipy get_window default).
    symmetric: 0.5 - 0.5 cos(2 pi k / (n - 1)).
    """
    if n < 2:
        raise ValueError("n must be >= 2")
    k = np.arange(n)
    denom = (n - 1) if symmetric else n
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * k / denom)


@dataclass(frozen=True)
class Spectrum:
    freqs_hz: np.ndarray  # (n//2 + 1,)
    coeffs: np.ndarray  # (axes, n//2 + 1) complex, after scaling
    scaling: SpectrumScaling

    @property
    def power(self) -> np.ndarray:
        """|X|^2 per bin."""
        return self.coeffs.real**2 + self.coeffs.imag**2

    @property
    def magnitude(self) -> np.ndarray:
        return np.sqrt(self.power)


def compute_spectrum(
    dc_removed: np.ndarray,
    sample_rate_hz: float,
    hann_symmetric: bool = False,
    scaling: SpectrumScaling = "none",
) -> Spectrum:
    """rfft of (dc_removed * Hann). dc_removed shape (axes, n).

    scaling "none":          X as returned by rfft (default; the literal reading of the contract).
    scaling "coherent_gain": X / mean(window). The contract lists spectrum scaling as TBD ("e.g. coherent gain
                             correction"); this restores the amplitude of a bin-centred tone only, and does
                             not include any 1/N factor.
    """
    n = dc_removed.shape[-1]
    w = hann(n, hann_symmetric)
    coeffs = np.fft.rfft(dc_removed * w, axis=-1)
    if scaling == "coherent_gain":
        coeffs = coeffs / w.mean()
    elif scaling != "none":
        raise ValueError(f"unknown spectrum scaling {scaling!r}")
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    return Spectrum(freqs, coeffs, scaling)
