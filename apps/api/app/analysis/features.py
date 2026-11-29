"""Feature extraction per contracts/features.md.

Names/order: for axis in (x, y, z): rms, peak, crest_factor, kurtosis, dominant_frequency, band_energy_0..K-1.
Time-domain features use the DC-removed signal BEFORE the Hann window; dominant_frequency and band_energy use
the spectrum AFTER the Hann window.

Parameters the contract leaves TBD are explicit fields of FeatureParams (see docs/requests.md):
band_edges_hz and kurtosis_definition have no defaults on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from app.analysis.spectrum import SpectrumScaling, compute_spectrum, remove_dc
from app.analysis.windowing import Window
from app.sensor.config import SensorConfig
from app.sensor.limits import usable_max_frequency_hz

AXES = ("x", "y", "z")
BASE_FEATURES = ("rms", "peak", "crest_factor", "kurtosis", "dominant_frequency")


class IncompleteWindowError(ValueError):
    """Raised when an incomplete window would be handed to a model or baseline."""


@dataclass(frozen=True)
class FeatureParams:
    # Band k covers [edges[k], edges[k+1]) Hz; len(edges) - 1 bands. Contract: band count/edges TBD.
    band_edges_hz: tuple[float, ...]
    # "pearson": normal = 3. "excess": normal = 0. Contract: TBD.
    kurtosis_definition: Literal["pearson", "excess"]
    # Contract: spectrum scaling TBD.
    spectrum_scaling: SpectrumScaling = "none"
    hann_symmetric: bool = False
    # Value used where the contract does not define the result: crest_factor with rms == 0, kurtosis with
    # zero variance, dominant_frequency of an all-zero spectrum. NaN would break models, so a number is used.
    degenerate_value: float = 0.0

    def __post_init__(self) -> None:
        e = self.band_edges_hz
        if len(e) < 2 or any(b <= a for a, b in zip(e, e[1:], strict=False)) or e[0] < 0:
            raise ValueError("band_edges_hz needs >= 2 strictly increasing non-negative edges")
        if self.kurtosis_definition not in ("pearson", "excess"):
            raise ValueError("kurtosis_definition must be 'pearson' or 'excess'")

    @property
    def n_bands(self) -> int:
        return len(self.band_edges_hz) - 1


def feature_order(params: FeatureParams) -> list[str]:
    per_axis = [*BASE_FEATURES, *(f"band_energy_{k}" for k in range(params.n_bands))]
    return [f"{ax}_{name}" for ax in AXES for name in per_axis]


class _Hidden:
    """Opaque holder so dataclasses.asdict/repr do not print or expose the array of an unchecked vector.
    Not a security boundary: ``replace(fv, complete=True)`` or ``.array`` still bypass the guard on purpose-built
    misuse; the guard targets accidental use."""

    __slots__ = ("array",)

    def __init__(self, array: np.ndarray) -> None:
        self.array = array

    def __repr__(self) -> str:
        return "<values hidden; use FeatureVector.values / diagnostic_values>"


@dataclass(frozen=True, eq=False)
class FeatureVector:
    names: tuple[str, ...]
    _values: _Hidden  # float64 array, same order as names; access via .values / .diagnostic_values
    window_index: int
    session_id: int
    t_start_s: float
    time_synced: bool
    complete: bool
    # Highest frequency that can be trusted (min(Nyquist, sensor bandwidth)); never extended.
    reliable_max_hz: float | None = None
    alias_risk: bool | None = None  # None = no sensor context given, aliasing not assessed
    unknown_loss: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def values(self) -> np.ndarray:
        """Feature values of a COMPLETE window. Incomplete windows are computed from zero-filled data, so
        their numbers are not measurements: reading them here raises. Use ``diagnostic_values`` explicitly."""
        if not self.complete:
            raise IncompleteWindowError("values of an incomplete window are not usable; see diagnostic_values")
        return self._values.array

    @property
    def diagnostic_values(self) -> np.ndarray:
        """Values regardless of completeness. Never show these as measurements or feed them to a model."""
        return self._values.array

    @property
    def model_eligible(self) -> bool:
        return self.complete

    def to_model_input(self) -> np.ndarray:
        if not self.complete:
            raise IncompleteWindowError("incomplete window must not reach the model or baseline")
        return self._values.array

    def as_dict(self) -> dict[str, float]:
        return dict(zip(self.names, (float(v) for v in self.values), strict=True))


def _kurtosis(x: np.ndarray, definition: str, degenerate: float) -> float:
    m2 = float(np.mean(x**2))  # x is DC-removed so this is the population variance
    if m2 <= 0.0:
        return degenerate
    k = float(np.mean(x**4)) / (m2 * m2)
    return k - 3.0 if definition == "excess" else k


def extract_features(
    window: Window,
    params: FeatureParams,
    *,
    sensor: SensorConfig | None,
) -> FeatureVector:
    """Features for one window. Incomplete windows are still computed (for display) but flagged and refused
    by ``values`` / ``to_model_input``.

    ``sensor`` is required (pass None explicitly only when there is no sensor context, e.g. offline data). With a
    SensorConfig the reliable range and alias risk are derived from it, so an alias-prone setup (bandwidth >
    Nyquist) always carries the warning; the window's sample rate must match the config. Without it a warning
    states that aliasing was not assessed. These warnings never change values."""
    reliable_max_hz: float | None = None
    alias_risk: bool | None = None
    if sensor is not None:
        if abs(sensor.sample_rate_hz - window.sample_rate_hz) > 1e-9:
            raise ValueError("window sample rate does not match the sensor config")
        reliable_max_hz = usable_max_frequency_hz(sensor.sample_rate_hz, sensor.dlpf_cfg)
        alias_risk = sensor.alias_risk
    fs = window.sample_rate_hz
    nyquist = fs / 2.0
    if params.band_edges_hz[-1] > nyquist:
        raise ValueError(f"band edge {params.band_edges_hz[-1]} Hz exceeds Nyquist {nyquist} Hz")
    x = remove_dc(window.data)
    spec = compute_spectrum(x, fs, params.hann_symmetric, params.spectrum_scaling)
    power = spec.power
    freqs = spec.freqs_hz
    edges = params.band_edges_hz
    warnings: list[str] = []
    values: list[float] = []
    for ax in range(3):
        sig = x[ax]
        rms = float(np.sqrt(np.mean(sig**2)))
        peak = float(np.max(np.abs(sig)))
        crest = peak / rms if rms > 0.0 else params.degenerate_value
        kurt = _kurtosis(sig, params.kurtosis_definition, params.degenerate_value)
        p = power[ax]
        if p[1:].max() > 0.0:
            dom = float(freqs[1 + int(np.argmax(p[1:]))])
        else:
            dom = params.degenerate_value
        bands = [float(p[(freqs >= lo) & (freqs < hi)].sum()) for lo, hi in zip(edges[:-1], edges[1:], strict=True)]
        values.extend([rms, peak, crest, kurt, dom, *bands])
        if reliable_max_hz is not None and dom > reliable_max_hz:
            warnings.append(f"{AXES[ax]}_dominant_frequency above reliable range {reliable_max_hz} Hz")
    if alias_risk is None:
        warnings.append("sensor context not provided: aliasing and bandwidth limits were not assessed")
    elif alias_risk:
        warnings.append(
            f"aliasing possible: sensor bandwidth exceeds Nyquist ({nyquist} Hz); folded content may appear in any bin"
        )
    if reliable_max_hz is not None and edges[-1] > reliable_max_hz:
        warnings.append(f"band edges extend above reliable range {reliable_max_hz} Hz")
    return FeatureVector(
        names=tuple(feature_order(params)),
        _values=_Hidden(np.asarray(values, dtype=np.float64)),
        window_index=window.window_index,
        session_id=window.session_id,
        t_start_s=window.t_start_s,
        time_synced=window.time_synced,
        complete=window.complete,
        reliable_max_hz=reliable_max_hz,
        alias_risk=alias_risk,
        unknown_loss=window.unknown_loss,
        warnings=tuple(warnings),
    )
