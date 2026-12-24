"""Reference sensor for calibration: a Hansford HS-421T read through an ADS1115 on the Pi's I2C bus.

The sensor's 0-5 V output is the velocity RMS (mm/s) already computed by the sensor, a slow DC level. So there is
no waveform to analyse and no sample clock to measure: the ADS1115 is polled over I2C about ten times a second for
a fixed duration, the readings are turned into mm/s with a two-point mapping and a summary (mean, min, max) is
stored. The main sensor (MPU-6050) is measured separately on its own and the two stored results are compared
afterwards; nothing here depends on the MPU-6050 or runs at the same time as it.

Same pattern as app.live.measurer: a worker thread, the browser polls `frame()`, and a session ends by itself when
the duration is over or when the browser stops polling.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from app.calibration.ads1115 import Ads1115

log = logging.getLogger("vimpac.hs")

CONFIG_NAME = "hs_config.json"
POLL_HZ = 10.0
MIN_DURATION_S, MAX_DURATION_S, DEFAULT_DURATION_S = 10, 600, 30
# a reading outside this range of volts is not the sensor's 0-5 V output: broken wire, wrong pin or no supply
V_LOW, V_HIGH = -0.1, 5.3
IDLE_TIMEOUT_S = 30.0
LIVE_SECONDS = 60  # how much history the live view keeps (one point per second)
LEVEL_SECONDS = 20  # min / mean / max of the live view cover this long, like the main sensor's


class HsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------------- configuration (volts -> mm/s) ----------------
def default_config() -> dict[str, Any]:
    """Starting point only: 0 V = 0 mm/s and 5 V = 20 mm/s, the 0-5 V version of a 0-20 mm/s range. Check the range
    code on the sensor's label. The page keeps warning (`configured` false) until a mapping is saved."""
    return {"a": {"volts": 0.0, "value": 0.0}, "b": {"volts": 5.0, "value": 20.0}}


def validate_config(cfg: dict[str, Any]) -> dict[str, Any]:
    try:
        out = {k: {"volts": float(cfg[k]["volts"]), "value": float(cfg[k]["value"])} for k in ("a", "b")}
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HsError("hs_bad_config") from None
    if not all(np.isfinite([out[k][f] for k in out for f in ("volts", "value")])):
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


def to_value(volts: np.ndarray | float, cfg: dict[str, Any]) -> Any:
    """Straight line through the two configured points."""
    a, b = cfg["a"], cfg["b"]
    slope = (b["value"] - a["value"]) / (b["volts"] - a["volts"])
    return a["value"] + (volts - a["volts"]) * slope


# ---------------- summary ----------------
def summarize(volts: list[float], cfg: dict[str, Any], hz: float = POLL_HZ) -> dict[str, Any]:
    """Readings in volts -> mean/min/max in mm/s. Min and max are of one-second averages, so the electrical noise of
    single readings does not decide them (the sensor's own output already is an average)."""
    if not volts:
        raise HsError("hs_no_data")
    v = np.asarray(volts, dtype=float)
    per_s = max(1, round(hz))
    blocks = [v[i : i + per_s] for i in range(0, len(v) - per_s + 1, per_s)] or [v]
    values = np.array([float(to_value(b.mean(), cfg)) for b in blocks])
    return {
        "mean_mms": float(to_value(v.mean(), cfg)),
        "min_mms": float(values.min()),
        "max_mms": float(values.max()),
        "samples": len(v),
        "volts_mean": float(v.mean()),
        "out_of_range": bool((v < V_LOW).any() or (v > V_HIGH).any()),
    }


class LiveWindow:
    """What the live view shows: one-second averages of the last minute, in mm/s (not stored anywhere)."""

    def __init__(self, cfg: dict[str, Any], hz: float) -> None:
        self._cfg, self._per_s = cfg, max(1, round(hz))
        self._second: list[float] = []
        self._values: deque[float] = deque(maxlen=LIVE_SECONDS)

    def add(self, volts: float) -> None:
        self._second.append(volts)
        if len(self._second) >= self._per_s:
            self._values.append(float(to_value(float(np.mean(self._second)), self._cfg)))
            self._second = []

    def frame(self) -> dict[str, Any] | None:
        """None until the first full second. `history` is oldest first, the last point is now."""
        if not self._values:
            return None
        last = list(self._values)[-LEVEL_SECONDS:]
        return {
            "now": self._values[-1],
            "min20": min(last),
            "mean20": float(np.mean(last)),
            "max20": max(last),
            "history": list(self._values),
        }


# ---------------- converter ----------------
class Adc(Protocol):
    def read_volts(self) -> float: ...
    def close(self) -> None: ...


def open_ads1115(bus: int) -> Adc:
    try:
        return Ads1115(bus)
    except (ImportError, OSError, ValueError) as exc:
        raise HsError("hs_unavailable") from exc


# ---------------- session ----------------
class HsMeasurer:
    """One recording of the reference sensor at a time. `on_done(setup, result)` stores it and returns its id."""

    def __init__(
        self,
        config: HsConfigStore,
        adc_factory: Callable[[], Adc],
        on_done: Callable[[dict[str, Any], dict[str, Any]], int],
        idle_timeout_s: float = IDLE_TIMEOUT_S,
        poll_hz: float = POLL_HZ,
        perf: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self._adc_factory, self._on_done = adc_factory, on_done
        self._idle, self._hz, self._perf = idle_timeout_s, poll_hz, perf
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state: dict[str, Any] = self._blank("idle")
        self._last_poll = 0.0

    @staticmethod
    def _blank(state: str, message: str | None = None) -> dict[str, Any]:
        return {"state": state, "message": message, "progress": None, "current": None, "live": None, "result": None}

    def running(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    def start(self, setup: dict[str, Any]) -> None:
        """setup: duration_s (None = live view only: runs until stopped and stores nothing), point, machine_id, plus
        whatever on_done needs (user, time_synced)."""
        self.stop()
        with self._lock:
            self._stop = threading.Event()
            self._state = self._blank("connecting")
            self._last_poll = self._perf()
            self._thread = threading.Thread(target=self._run, args=(self._stop, dict(setup)), daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            ev, th = self._stop, self._thread
        ev.set()
        if th is not None and th is not threading.current_thread():
            th.join(timeout=5)
        with self._lock:
            self._state = self._blank("idle")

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

    def _run(self, stop: threading.Event, setup: dict[str, Any]) -> None:
        adc = None
        try:
            cfg = validate_config(self.config.load())
            duration = float(setup["duration_s"]) if setup.get("duration_s") is not None else None
            adc = self._adc_factory()
            window = LiveWindow(cfg, self._hz)
            volts: list[float] = []
            samples, started = 0, self._perf()
            next_at = started
            while not stop.is_set():
                v = adc.read_volts()
                samples += 1
                if duration is not None:  # a live view keeps no samples
                    volts.append(v)
                window.add(v)
                elapsed = self._perf() - started
                self._set(
                    stop,
                    state="running",
                    current={"volts": v, "value": float(to_value(v, cfg))},
                    live=window.frame(),
                    progress={"elapsed_s": round(elapsed, 1), "duration_s": duration, "samples": samples},
                )
                if duration is not None and elapsed >= duration:
                    break
                with self._lock:
                    stale = self._perf() - self._last_poll > self._idle
                if stale:  # browser gone: release the converter, store nothing
                    self._set(stop, **self._blank("idle"))
                    return
                next_at += 1.0 / self._hz
                stop.wait(max(0.0, next_at - self._perf()))
            if stop.is_set():
                return
            result = summarize(volts, cfg, self._hz)
            result["duration_s"] = round(elapsed, 1)
            result["id"] = self._on_done(setup, result)
            self._set(stop, state="done", result=result)
        except HsError as exc:
            self._set(stop, **self._blank("error", exc.code))
        except OSError:  # I2C failed while reading
            self._set(stop, **self._blank("error", "hs_unavailable"))
        except Exception as exc:  # noqa: BLE001 - never leak details; the type goes to the log
            log.error("reference sensor failed: %s", type(exc).__name__)
            self._set(stop, **self._blank("error", "internal"))
        finally:
            if adc is not None:
                try:
                    adc.close()
                except OSError:
                    pass
