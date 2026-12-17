"""Reference sensor for calibration: a Hansford HS-421T read through an ADS1115 ADC on the Pi's I2C bus.

The HS sensor is analog and the Pi has no ADC. The ADS1115 converts continuously and pulses ALERT/RDY after each
conversion (app.calibration.ads1115); this module measures the real sample rate from those pulses and turns the
samples into the same numbers the MPU-6050 live view shows (velocity RMS, displacement, spectrum), so the two
sensors can be compared on one machine.

Time comes from the kernel's monotonic timestamps of the pulses, never from the system clock (no RTC). Missed
pulses show up as gaps in the pulse number, are filled by interpolation and counted in `dropPct`.

Same pattern as app.live.measurer: a worker thread, a pure `compute_hs_frame`, the browser polls `frame()` and the
session ends by itself when it stops polling.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from app.analysis.preprocess import (
    DEFAULT_PARAMS,
    GRAVITY_MS2,
    integrate_band,
    resample_fft,
    to_displacement_um,
    to_velocity_mms,
    trim_edges,
)
from app.calibration.ads1115 import FULL_SCALE_V, NOMINAL_SPS, SUPPLY_V, Ads1115

log = logging.getLogger("vimpac.hs")

MAX_GAP = 200  # a bigger jump in seq (a long stall) restarts the buffer
CONFIG_NAME = "hs_config.json"
LEVEL_HISTORY = 20
WAVE_RATE_HZ, WAVE_SECONDS = 100, 3
SPEC_STEP_HZ, SPEC_MAX_HZ = 0.5, 200.0
PEAK_TOLERANCE_HZ = 1.0
NO_DATA_S = 3.0  # no ready pulse for this long: the wiring or the converter is gone
CONNECT_S = 8.0
RATE_SPAN_S = 1.0  # pulses timed for this long before the first use of the sample rate

CLIP_HIGH = int((SUPPLY_V - 0.02) / FULL_SCALE_V * 32768)  # counts just under the supply rail
QUANTITIES = ("accel_g", "velocity_mms")
# docs/hs-reference-setup.md: R1 10 kOhm in series and C1 47 nF to ground at AIN0, the sensor wired straight in
DEFAULT_LOWPASS_HZ = round(1 / (2 * np.pi * 10_000 * 47e-9), 1)


class HsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------------- configuration (volts -> physical value) ----------------
def default_config() -> dict[str, Any]:
    """Starting point only: 100 mV/g as the Hansford 421-series sheets give for the AC output. The volts are the
    voltage at AIN0: the sensor's bias (about 3 V) is 0 g, and its mean is removed from the signal anyway.

    The page keeps warning (`configured` false) until a mapping is saved, so this is never taken as verified."""
    return {
        "quantity": "accel_g",
        "a": {"volts": 3.0, "value": 0.0},
        "b": {"volts": 3.1, "value": 1.0},
        "lowpass_hz": DEFAULT_LOWPASS_HZ,
        "highpass_hz": None,  # the sensor is wired straight to the pin
    }


def _cutoff(raw: Any) -> float | None:
    """Optional filter cutoff in Hz: None / missing = no such filter."""
    if raw is None:
        return None
    try:
        hz = float(raw)
    except (TypeError, ValueError):
        raise HsError("hs_bad_config") from None
    if not np.isfinite(hz) or not 0 < hz <= 100_000:
        raise HsError("hs_bad_config")
    return hz


def validate_config(cfg: dict[str, Any]) -> dict[str, Any]:
    try:
        out = {
            "quantity": cfg["quantity"],
            "a": {"volts": float(cfg["a"]["volts"]), "value": float(cfg["a"]["value"])},
            "b": {"volts": float(cfg["b"]["volts"]), "value": float(cfg["b"]["value"])},
            "lowpass_hz": _cutoff(cfg.get("lowpass_hz")),
            "highpass_hz": _cutoff(cfg.get("highpass_hz")),
        }
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HsError("hs_bad_config") from None
    finite = all(np.isfinite([out[k][f] for k in ("a", "b") for f in ("volts", "value")]))
    if out["quantity"] not in QUANTITIES or not finite:
        raise HsError("hs_bad_config")
    if out["a"]["volts"] == out["b"]["volts"] or out["a"]["value"] == out["b"]["value"]:
        raise HsError("hs_bad_config")  # the two points must define a slope
    return out


class HsConfigStore:
    def __init__(self, directory: str) -> None:
        self._path = Path(directory) / CONFIG_NAME
        self._lock = threading.Lock()

    def configured(self) -> bool:
        return self._path.is_file()

    def load(self) -> dict[str, Any]:
        with self._lock:
            try:
                return validate_config(json.loads(self._path.read_text(encoding="utf-8")))
            except (OSError, ValueError, HsError):
                return default_config()

    def save(self, cfg: dict[str, Any]) -> dict[str, Any]:
        clean = validate_config(cfg)
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(clean), encoding="utf-8")
            os.replace(tmp, self._path)  # never a half-written file after a power cut
        return clean


def to_value(volts: np.ndarray, cfg: dict[str, Any]) -> np.ndarray:
    """Straight line through the two configured points."""
    a, b = cfg["a"], cfg["b"]
    slope = (b["value"] - a["value"]) / (b["volts"] - a["volts"])
    return a["value"] + (volts - a["volts"]) * slope


# ---------------- samples ----------------
class SamplePlacer:
    """Puts samples on a gap-free grid: missing pulse numbers are interpolated and counted."""

    def __init__(self, maxlen: int) -> None:
        self.counts: deque[float] = deque(maxlen=maxlen)
        self._last_seq: int | None = None
        self.received = 0
        self.dropped = 0
        self.total = 0  # samples placed since start (received + interpolated)

    def add(self, seq: int, value: int) -> int:
        """Returns how many samples were appended (1 + interpolated ones)."""
        if self._last_seq is None:
            gap = 0
        else:
            gap = (seq - self._last_seq - 1) & 0xFFFF
            if gap > MAX_GAP or gap > 0x8000:  # restart or a backwards step: begin again
                self.counts.clear()
                gap = 0
        n = 1
        if gap and self.counts:
            prev = self.counts[-1]
            for k in range(1, gap + 1):
                self.counts.append(prev + (value - prev) * k / (gap + 1))
            self.dropped += gap
            n += gap
        self.counts.append(float(value))
        self._last_seq = seq
        self.received += 1
        self.total += n
        return n

    def drain_loss(self) -> float:
        """Percent lost since the last call (and reset)."""
        seen = self.received + self.dropped
        pct = 100.0 * self.dropped / seen if seen else 0.0
        self.received = self.dropped = 0
        return pct


# ---------------- known response of the reference chain ----------------
def chain_response(f: np.ndarray, fs: float, lowpass_hz: float | None, highpass_hz: float | None) -> np.ndarray:
    """Magnitude of what sits between the sensor and the samples we receive, at frequencies f (Hz): the ADS1115
    averaging its input over one conversion period (1/fs), the first-order RC low-pass in front of the pin and the
    first-order high-pass of an AC coupling, if one is fitted. Known formulas, not fitted to data;
    the converter averaging model is still to be checked with a signal generator (docs/hardware-checklist.md)."""
    mag = np.abs(np.sinc(f / fs))  # np.sinc(x) = sin(pi x) / (pi x)
    if lowpass_hz:
        mag = mag / np.sqrt(1.0 + (f / lowpass_hz) ** 2)
    if highpass_hz:
        ratio = f / highpass_hz
        mag = mag * ratio / np.sqrt(1.0 + ratio**2)
    return mag


def equalize(x: np.ndarray, fs: float, lowpass_hz: float | None, highpass_hz: float | None) -> np.ndarray:
    """Divide the known chain response out of x (n, 1) inside the velocity band, so amplitudes read true there.

    Magnitude only (zero phase): RMS, displacement and spectrum come out right, the waveform keeps the small phase
    shift of the analog parts. Outside the band nothing is changed (no boost of noise)."""
    n = len(x)
    spec = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1.0 / fs)
    band = (f >= DEFAULT_PARAMS.band_low_hz) & (f <= min(DEFAULT_PARAMS.band_high_hz, 0.9 * fs / 2))
    gain = np.ones_like(f)
    gain[band] = 1.0 / chain_response(f[band], fs, lowpass_hz, highpass_hz)
    return np.fft.irfft(spec * gain[:, None], n=n, axis=0)


# ---------------- signal ----------------
def _peak_amp(freqs: np.ndarray, amp: np.ndarray, hz: float) -> float:
    m = np.abs(freqs - hz) <= PEAK_TOLERANCE_HZ
    return float(amp[m].max()) if m.any() else 0.0


def compute_hs_frame(
    counts: np.ndarray,
    fs: float,
    cfg: dict[str, Any],
    setup: dict[str, Any],
    levels: deque[float],
    elapsed_s: float,
    drop_pct: float,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """The last seconds of signed ADS1115 counts (uniform at fs, the measured rate) -> HsFrame dict (camelCase,
    contracts/openapi.yaml).

    Same velocity chain as the MPU-6050 view (band 10-250 Hz, edges trimmed) so the numbers compare directly.
    Returns None while there is too little signal.
    """
    n3 = int(WAVE_SECONDS * fs)
    if len(counts) < n3 + 2 * int(0.5 * fs) + 1:
        return None
    volts = counts * FULL_SCALE_V / 32768
    value = to_value(volts, cfg)[:, None]
    lp, hp = cfg.get("lowpass_hz"), cfg.get("highpass_hz")
    if cfg["quantity"] == "accel_g":
        acc = equalize((value - value.mean()) * GRAVITY_MS2, fs, lp, hp)  # m/s^2, DC bias removed
        vel_full = to_velocity_mms(acc, fs)
        disp_full = to_displacement_um(acc, fs)
    else:  # velocity output in mm/s
        value = equalize(value, fs, lp, hp)
        vel_full = integrate_band(value, fs, 0)  # band-pass only
        acc = integrate_band(value / 1000.0, fs, -1)  # derivative of m/s -> m/s^2
        disp_full = integrate_band(value / 1000.0, fs, 1) * 1e6
    vel, disp = trim_edges(vel_full, fs), trim_edges(disp_full, fs)
    acc = trim_edges(acc, fs)
    if len(vel) < n3:
        return None
    last3 = vel[-n3:]
    rms = float(np.sqrt(np.mean(last3**2)))
    levels.append(rms)

    wave = resample_fft(last3, fs, WAVE_RATE_HZ)[:, 0]
    t = (elapsed_s - WAVE_SECONDS + np.arange(len(wave)) / WAVE_RATE_HZ).tolist()

    seg = vel[-int(4 * fs) :] if len(vel) >= 4 * fs else last3
    n = len(seg)
    hann = np.hanning(n)
    amp = np.abs(np.fft.rfft((seg[:, 0] - seg[:, 0].mean()) * hann)) * (2.0 / (n * hann.mean()))
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    grid_hz = np.arange(0.0, SPEC_MAX_HZ + SPEC_STEP_HZ / 2, SPEC_STEP_HZ)
    spec = np.interp(grid_hz, freqs, amp)

    marks: list[tuple[str, float]] = []
    rpm, supply = setup.get("rpm"), setup.get("supply_hz")
    if rpm:
        marks += [("1× รอบหมุน", rpm / 60.0), ("2× รอบหมุน", 2 * rpm / 60.0)]
    if supply:
        marks.append(("2× ความถี่ไฟ", 2 * float(supply)))
    peaks = [{"label": lb, "hz": hz, "v": _peak_amp(freqs, amp, hz)} for lb, hz in marks if hz <= SPEC_MAX_HZ]

    lv = list(levels)
    window = counts[-int((WAVE_SECONDS + 1) * fs) :]
    return {
        "elapsedSec": round(elapsed_s, 1),
        "rms": rms,
        "displacement": float(np.ptp(disp[-n3:])),
        "level": rms,
        "min20": min(lv),
        "mean20": float(np.mean(lv)),
        "max20": max(lv),
        "peakAccel": float(np.abs(acc[-n3:]).max()),
        "dropPct": round(drop_pct, 2),
        "clipping": bool(window.min() <= 0 or window.max() >= CLIP_HIGH),
        "sampleRateHz": float(fs),
        "adcBits": 16,
        "correction": {"lowpassHz": lp, "highpassHz": hp},
        "waveform": {"t": t, "v": wave.tolist()},
        "spectrum": {"hz": grid_hz.tolist(), "v": spec.tolist()},
        "peaks": peaks,
        "at": (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
    }


# ---------------- converter ----------------
class Adc(Protocol):
    def read(self, timeout: float) -> list[tuple[int, int, int]]: ...  # (pulse number, counts, timestamp_ns)
    def close(self) -> None: ...


def open_ads1115(bus: int, rdy_gpio: int, gpiochip: str) -> Adc:
    try:
        return Ads1115(bus, rdy_gpio, gpiochip)
    except (ImportError, OSError, ValueError) as exc:
        raise HsError("hs_unavailable") from exc


class SampleClock:
    """The converter's real rate: pulses counted against their monotonic timestamps since the first one."""

    def __init__(self) -> None:
        self._first: tuple[int, int] | None = None
        self._last: tuple[int, int] | None = None

    def add(self, seq: int, t_ns: int) -> None:
        if self._first is None:
            self._first = (seq, t_ns)
        self._last = (seq, t_ns)

    def span_s(self) -> float:
        return (self._last[1] - self._first[1]) / 1e9 if self._first and self._last else 0.0

    def rate(self) -> float:
        span = self.span_s()
        return (self._last[0] - self._first[0]) / span if span > 0 and self._first and self._last else 0.0


# ---------------- session ----------------
class HsMeasurer:
    def __init__(
        self,
        config: HsConfigStore,
        adc_factory: Callable[[], Adc],
        window_s: float = 6.0,
        idle_timeout_s: float = 30.0,
        perf: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.config = config
        self._adc_factory = adc_factory
        self._window_s, self._idle = window_s, idle_timeout_s
        self._perf = perf
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state: dict[str, Any] = {"state": "idle", "message": None, "frame": None}
        self._setup: dict[str, Any] = {}
        self._last_poll = 0.0

    def running(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    def start(self, setup: dict[str, Any]) -> None:
        self.stop()
        with self._lock:
            self._stop = threading.Event()
            self._state = {"state": "connecting", "message": None, "frame": None}
            self._setup = dict(setup)
            self._last_poll = self._perf()
            self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            ev, th = self._stop, self._thread
        ev.set()
        if th is not None and th is not threading.current_thread():
            th.join(timeout=5)
        with self._lock:
            self._state = {"state": "idle", "message": None, "frame": None}

    def frame(self) -> dict[str, Any]:
        with self._lock:
            self._last_poll = self._perf()
            out = dict(self._state)
        out["config"] = self.config.load()
        out["configured"] = self.config.configured()
        return out

    def _set(self, stop: threading.Event, **kw: Any) -> None:
        with self._lock:
            if not stop.is_set():  # a stopped session must not overwrite the state of its successor
                self._state.update(kw)

    def _run(self, stop: threading.Event) -> None:
        adc = None
        try:
            cfg = validate_config(self.config.load())
            adc = self._adc_factory()
            clock = SampleClock()
            placer = SamplePlacer(int(self._window_s * NOMINAL_SPS * 1.2))  # the chip may run 10 % fast
            levels: deque[float] = deque(maxlen=LEVEL_HISTORY)
            since_frame, started = 0, self._perf()
            last_data = started
            while not stop.is_set():
                samples = adc.read(0.2)
                for seq, value, t_ns in samples:
                    clock.add(seq, t_ns)
                    since_frame += placer.add(seq & 0xFFFF, value)
                now = self._perf()
                if samples:
                    last_data = now
                elif now - last_data > NO_DATA_S:
                    raise HsError("hs_unavailable")  # no ALERT/RDY pulses: wiring or chip
                if clock.span_s() < RATE_SPAN_S:
                    if now - started > CONNECT_S:
                        raise HsError("hs_unavailable")
                    continue
                self._set(stop, state="running")
                fs = clock.rate()
                if since_frame >= fs:
                    since_frame -= int(fs)
                    with self._lock:
                        setup = dict(self._setup)
                    frame = compute_hs_frame(
                        np.array(placer.counts), fs, cfg, setup, levels, placer.total / fs, placer.drain_loss()
                    )
                    if frame is not None:
                        self._set(stop, frame=frame)
                    with self._lock:
                        stale = self._perf() - self._last_poll > self._idle
                    if stale:
                        break  # browser gone: release the converter
            self._set(stop, state="idle", frame=None)
        except HsError as exc:
            self._set(stop, state="error", message=exc.code, frame=None)
        except OSError:  # I2C or GPIO failed while reading
            self._set(stop, state="error", message="hs_unavailable", frame=None)
        except Exception as exc:  # noqa: BLE001 - never leak details; the type goes to the log
            log.error("reference sensor failed: %s", type(exc).__name__)
            self._set(stop, state="error", message="internal", frame=None)
        finally:
            if adc is not None:
                try:
                    adc.close()
                except OSError:
                    pass
