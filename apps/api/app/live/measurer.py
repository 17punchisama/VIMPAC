"""Live measurement: reads the MPU-6050, once a second turns the last few seconds into a dashboard frame.

One session at a time. A background thread polls the sensor (like the recorder, proven on the Pi) and keeps a
short ring buffer; `compute_frame` is a pure function so it can be tested without hardware or threads.
The browser polls `frame()` about once a second; if it stops polling the session ends by itself and the
sensor is released (a closed tab must not keep the I2C bus busy).

The motor setup (rpm, supply frequency) only draws the reference peaks, so it can be changed while running
(`update_setup`) and applies from the next frame, without levelling the sensor again.
With `gyro=True` (the 6-axis motion screen) every read also takes the gyroscope and frames carry `motion`.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.analysis.preprocess import (
    GRAVITY_MS2,
    denoise,
    integrate_band,
    load_noise_profile,
    prepare_accel,
    resample_fft,
    to_displacement_um,
    to_dynamic,
    to_velocity_mms,
    trim_edges,
    uniformize,
)
from app.collect.recorder import (
    GYRO_RANGE_DPS,
    PROFILE_NAME,
    SENSOR_RATE,
    RecorderError,
    calibrate,
    open_sensor,
    read_accel,
    read_motion,
)

log = logging.getLogger("vimpac.live")

RANGE_MS2 = 2 * GRAVITY_MS2  # recorder.open_sensor sets +/-2 g
CLIP_FRACTION = 0.98
LEVEL_HISTORY = 20
SPEC_STEP_HZ, SPEC_MAX_HZ = 0.5, 200.0
WAVE_RATE_HZ, WAVE_SECONDS = 100, 3
PEAK_TOLERANCE_HZ = 1.0


class LiveBusy(Exception):
    """The sensor is being used by a recording."""


def _peak_amp(freqs: np.ndarray, amp: np.ndarray, hz: float) -> float:
    m = np.abs(freqs - hz) <= PEAK_TOLERANCE_HZ
    return float(amp[m].max()) if m.any() else 0.0


def _axis_motion(x: np.ndarray, level: np.ndarray) -> dict[str, dict[str, float]]:
    """Per axis: largest excursion each way (pos, neg as positive numbers), peak-to-peak and RMS of `level`."""
    return {
        a: {
            "pos": float(max(x[:, i].max(), 0.0)),
            "neg": float(max(-x[:, i].min(), 0.0)),
            "pp": float(np.ptp(x[:, i])),
            "rms": float(np.sqrt(np.mean(level[:, i] ** 2))),
        }
        for i, a in enumerate("xyz")
    }


def compute_motion(
    ts: np.ndarray, gyro: np.ndarray, rotation: np.ndarray, disp3: np.ndarray, vel3: np.ndarray, fs: float
) -> dict[str, Any]:
    """6-axis summary of the last WAVE_SECONDS: linear displacement (um) / velocity RMS (mm/s) per axis, and
    angular displacement (deg) / angular-rate RMS (deg/s) about each axis, all in the levelled frame."""
    n3 = len(disp3)
    rate = to_dynamic(gyro, rotation, np.zeros(3))  # rotate only: angular velocity has no gravity term
    grid = uniformize(ts - ts[0], rate, fs)[1]
    w = trim_edges(integrate_band(grid, fs, 0), fs)[-n3:]  # band-limited rate, bias removed
    ang = trim_edges(integrate_band(grid, fs, 1), fs)[-n3:]  # deg
    span = float(ts[-1] - ts[0])
    return {
        "linear": _axis_motion(disp3, vel3),
        "angular": _axis_motion(ang, w),
        "rateHz": round((len(ts) - 1) / span, 1) if span > 0 else 0.0,
        "gyroClipping": bool(np.abs(gyro).max() >= CLIP_FRACTION * GYRO_RANGE_DPS),
    }


def compute_frame(
    ts: np.ndarray,
    raw: np.ndarray,
    rotation: np.ndarray,
    g_world: np.ndarray,
    profile: dict[str, np.ndarray] | None,
    setup: dict[str, Any],
    predictor: Any,
    levels: deque[float],
    elapsed_s: float,
    read_error_pct: float,
    now: datetime | None = None,
    gyro: np.ndarray | None = None,
) -> dict[str, Any] | None:
    """Samples of the last few seconds -> LiveFrame dict (camelCase, see contracts/openapi.yaml). None if too short.

    gyro: deg/s samples taken with `raw` (same timestamps) -> the frame also carries `motion`.
    """
    fs = SENSOR_RATE
    acc = to_dynamic(raw, rotation, g_world)
    grid, _ = prepare_accel(acc, SENSOR_RATE, fs, ts=ts - ts[0])
    den = denoise(grid, fs, profile)
    vel = trim_edges(to_velocity_mms(den, fs), fs)  # same chain as preprocess(): what the models were trained on
    disp = trim_edges(to_displacement_um(den, fs), fs)
    n3 = int(WAVE_SECONDS * fs)
    if len(vel) < n3:
        return None
    last3 = vel[-n3:]
    disp3 = disp[-n3:]
    rms = np.sqrt(np.mean(last3**2, axis=0))
    level = float(rms.max())
    levels.append(level)

    wave = resample_fft(last3, fs, WAVE_RATE_HZ)
    t = (elapsed_s - WAVE_SECONDS + np.arange(len(wave)) / WAVE_RATE_HZ).tolist()

    seg = vel[-int(4 * fs) :] if len(vel) >= 4 * fs else last3
    n = len(seg)
    hann = np.hanning(n)
    # amplitude of a sine in mm/s (peak); divided by the Hann coherent gain so peaks read true, unlike the model input
    amp = np.abs(np.fft.rfft((seg - seg.mean(axis=0)) * hann[:, None], axis=0)) * (2.0 / (n * hann.mean()))
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    grid_hz = np.arange(0.0, SPEC_MAX_HZ + SPEC_STEP_HZ / 2, SPEC_STEP_HZ)
    spec = [np.interp(grid_hz, freqs, amp[:, i]).tolist() for i in range(3)]

    peaks: list[dict[str, Any]] = []
    rpm, supply = setup.get("rpm"), setup.get("supply_hz")
    marks: list[tuple[str, float]] = []
    if rpm:
        marks += [("1× รอบหมุน", rpm / 60.0), ("2× รอบหมุน", 2 * rpm / 60.0)]
    if supply:
        marks.append(("2× ความถี่ไฟ", 2 * float(supply)))
    for label, hz in marks:
        if hz <= SPEC_MAX_HZ:
            peaks.append(
                {"label": label, "hz": hz, **{a: _peak_amp(freqs, amp[:, i], hz) for i, a in enumerate("xyz")}}
            )

    pred: dict[str, Any] | None = None
    if predictor is not None:
        # Resample the whole trimmed signal (as training does for whole recordings) and drop half a second at
        # both ends, where the FFT resampler's periodic-edge artefacts live; windows then cover ~4 s.
        v250 = resample_fft(vel, fs, 250.0)
        edge = int(0.5 * 250)
        pred = predictor.predict(v250[edge:-edge])
    lv = list(levels)
    return {
        "elapsedSec": round(elapsed_s, 1),
        "rms": {"x": float(rms[0]), "y": float(rms[1]), "z": float(rms[2])},
        "displacement": {a: float(np.ptp(disp3[:, i])) for i, a in enumerate("xyz")},
        "level": level,
        "min20": min(lv),
        "mean20": float(np.mean(lv)),
        "max20": max(lv),
        "peakAccel": float(np.abs(acc[-n3:]).max()),
        "readErrorPct": round(read_error_pct, 2),
        "clipping": bool(np.abs(raw).max() >= CLIP_FRACTION * RANGE_MS2),
        "waveform": {"t": t, "x": wave[:, 0].tolist(), "y": wave[:, 1].tolist(), "z": wave[:, 2].tolist()},
        "spectrum": {"hz": grid_hz.tolist(), "x": spec[0], "y": spec[1], "z": spec[2]},
        "peaks": peaks,
        "cnn": pred["cnn"] if pred else None,
        "xgb": pred["xgb"] if pred else None,
        "motion": compute_motion(ts, gyro, rotation, disp3, last3, fs) if gyro is not None else None,
        "at": (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
    }


class LiveMeasurer:
    def __init__(
        self,
        predictor: Any = None,
        noise_profile_dir: str = "",
        bus_factory: Callable[[], Any] = open_sensor,
        collect_busy: Callable[[], bool] = lambda: False,
        calibrate_s: float = 3.0,
        window_s: float = 6.0,
        frame_every_s: float = 1.0,
        idle_timeout_s: float = 30.0,
        perf: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.predictor = predictor
        self._profile_dir = noise_profile_dir
        self._bus_factory = bus_factory
        self.collect_busy = collect_busy
        self._calibrate_s, self._window_s, self._every, self._idle = (
            calibrate_s,
            window_s,
            frame_every_s,
            idle_timeout_s,
        )
        self._perf, self._sleep = perf, sleep  # injectable so tests can run on a virtual clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state: dict[str, Any] = {"state": "idle", "message": None, "frame": None}
        self._setup: dict[str, Any] = {}
        self._gyro = False
        self._last_poll = 0.0

    # ---- control ----
    def running(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    def start(self, setup: dict[str, Any], gyro: bool = False) -> None:
        if self.collect_busy():
            raise LiveBusy()
        self.stop()
        with self._lock:
            self._stop = threading.Event()
            self._state = {"state": "calibrating", "message": None, "frame": None}
            self._setup = dict(setup)
            self._gyro = gyro
            self._last_poll = self._perf()
            self._thread = threading.Thread(target=self._run, args=(self._stop, gyro), daemon=True)
            self._thread.start()

    def update_setup(self, setup: dict[str, Any]) -> bool:
        """Change rpm / supply frequency of the running session (next frame). False when nothing is running."""
        if not self.running():
            return False
        with self._lock:
            self._setup = dict(setup)
        return True

    def setup(self) -> dict[str, Any]:
        with self._lock:
            return {**self._setup, "gyro": self._gyro}

    def stop(self) -> None:
        with self._lock:
            ev, th = self._stop, self._thread
        ev.set()
        if th is not None and th is not threading.current_thread():
            th.join(timeout=5)
        with self._lock:
            if self._state["state"] != "error":
                self._state = {"state": "idle", "message": None, "frame": None}

    def frame(self) -> dict[str, Any]:
        with self._lock:
            self._last_poll = self._perf()
            return dict(self._state)

    # ---- worker ----
    def _profile(self) -> dict[str, np.ndarray] | None:
        p = Path(self._profile_dir) / PROFILE_NAME if self._profile_dir else None
        try:
            return load_noise_profile(p) if p is not None and p.is_file() else None
        except (OSError, ValueError):
            return None

    def _set(self, **kw: Any) -> None:
        with self._lock:
            self._state.update(kw)

    def _run(self, stop: threading.Event, gyro: bool = False) -> None:
        bus = None
        try:
            bus = self._bus_factory()
            rot, g_world = calibrate(bus, seconds=self._calibrate_s, max_std=None)
            profile = self._profile()
            self._set(state="running")
            keep = int(self._window_s * SENSOR_RATE * 1.1)
            ts: deque[float] = deque(maxlen=keep)
            raw: deque[list[float]] = deque(maxlen=keep)
            rates: deque[list[float]] = deque(maxlen=keep)
            levels: deque[float] = deque(maxlen=LEVEL_HISTORY)
            t0 = self._perf()
            next_t, next_frame = t0, t0 + self._every
            attempts = errors = 0
            period = 1.0 / SENSOR_RATE
            while not stop.is_set():
                now = self._perf()
                attempts += 1
                if gyro:
                    m = read_motion(bus)
                    s = m[0] if m is not None else None
                    if m is not None:
                        rates.append(m[1])
                else:
                    s = read_accel(bus)
                if s is None:
                    errors += 1
                else:
                    ts.append(now - t0)
                    raw.append(s)
                if now >= next_frame:
                    next_frame += self._every
                    if len(ts) > 1 and ts[-1] - ts[0] >= 0.8 * self._window_s:
                        err_pct = 100.0 * errors / max(attempts, 1)
                        attempts = errors = 0
                        ta, ra = np.array(ts), np.array(raw)
                        i0 = int(np.searchsorted(ta, ta[-1] - self._window_s))
                        with self._lock:
                            setup = dict(self._setup)
                        frame = compute_frame(
                            ta[i0:],
                            ra[i0:],
                            rot,
                            g_world,
                            profile,
                            setup,
                            self.predictor,
                            levels,
                            now - t0,
                            err_pct,
                            gyro=np.array(rates)[i0:] if gyro else None,
                        )
                        if frame is not None:
                            self._set(frame=frame)
                    with self._lock:
                        stale = self._perf() - self._last_poll > self._idle
                    if stale:
                        break  # browser gone: release the sensor
                next_t += period
                delay = next_t - self._perf()
                if delay > 0:
                    self._sleep(delay)
                else:
                    next_t = self._perf()
            self._set(state="idle", frame=None)
        except RecorderError as exc:
            self._set(state="error", message=exc.code, frame=None)
        except Exception as exc:  # noqa: BLE001 - never leak details; the type goes to the log
            log.error("live measuring failed: %s", type(exc).__name__)
            self._set(state="error", message="internal", frame=None)
        finally:
            if bus is not None:
                try:
                    bus.close()
                except OSError:
                    pass
