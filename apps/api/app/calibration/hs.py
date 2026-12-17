"""Reference sensor for calibration: a Hansford HS-421T read by an Arduino and streamed over USB serial.

The HS sensor is analog, so it cannot go to the Pi directly. An Arduino (tools/arduino/hs_reference) samples its
voltage and sends packets over USB; this module reads them and turns them into the same numbers the MPU-6050
live view shows (velocity RMS, displacement, spectrum), so the two sensors can be compared on one machine.

Wire format (see tools/arduino/hs_reference/hs_reference.ino):
    Pi -> Arduino  'S' start, 'X' stop
    Arduino -> Pi  one text line  `VIMPAC-HS fs=1000 max=8184 vref=5.000 os=8\\n`, then 6-byte packets
                   0xA5, seq (u16 LE), counts (u16 LE), checksum = XOR of the four bytes between
Time comes from the sequence number divided by `fs` (the Pi has no RTC and USB buffering has jitter); missing
packets show up as gaps in `seq`, are filled by interpolation and counted in `dropPct`.

Same pattern as app.live.measurer: a worker thread, a pure `compute_hs_frame`, the browser polls `frame()` and the
session ends by itself when it stops polling. The port is stdlib termios (Linux), no new dependency.
"""

from __future__ import annotations

import json
import logging
import os
import re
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

log = logging.getLogger("vimpac.hs")

BAUD = 500000  # exact on a 16 MHz AVR (UBRR=3, U2X)
SYNC = 0xA5
PACKET = 6
HEADER_RE = re.compile(rb"VIMPAC-HS fs=(\d+) max=(\d+) vref=([0-9.]+)(?: os=(\d+))?")
MAX_GAP = 200  # a bigger jump in seq (the Arduino restarted, or a long stall) restarts the buffer
CONFIG_NAME = "hs_config.json"
LEVEL_HISTORY = 20
WAVE_RATE_HZ, WAVE_SECONDS = 100, 3
SPEC_STEP_HZ, SPEC_MAX_HZ = 0.5, 200.0
PEAK_TOLERANCE_HZ = 1.0
NO_DATA_S = 3.0  # silent for this long while running: the cable or the Arduino is gone
CONNECT_S = 8.0  # an Uno resets when the port opens and needs ~2 s before it listens

QUANTITIES = ("accel_g", "velocity_mms")
# docs/hs-amplifier-build.md: R1 1 kOhm with C1 0.22 uF in front of A0, C2 1 uF with R3 100 kOhm coupling the sensor in
DEFAULT_LOWPASS_HZ = round(1 / (2 * np.pi * 1000 * 0.22e-6), 1)
DEFAULT_HIGHPASS_HZ = round(1 / (2 * np.pi * 100_000 * 1e-6), 2)


class HsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------------- configuration (volts -> physical value) ----------------
def default_config() -> dict[str, Any]:
    """Starting point only: 100 mV/g about a 3 V bias, as the Hansford 421-series sheets give for the AC output.

    The page keeps warning (`configured` false) until a mapping is saved, so this is never taken as verified."""
    return {
        "quantity": "accel_g",
        "a": {"volts": 3.0, "value": 0.0},
        "b": {"volts": 3.1, "value": 1.0},
        "lowpass_hz": DEFAULT_LOWPASS_HZ,
        "highpass_hz": DEFAULT_HIGHPASS_HZ,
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


# ---------------- packets ----------------
class PacketStream:
    """Byte stream -> (seq, counts) packets. Resynchronises on 0xA5 after garbage or a bad checksum."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self.header: tuple[int, int, float, int] | None = None  # fs, max counts, vref, conversions averaged per sample
        self.bad = 0

    def feed(self, data: bytes) -> list[tuple[int, int]]:
        self._buf += data
        if self.header is None:
            m = HEADER_RE.search(self._buf)
            nl = self._buf.find(b"\n", m.end()) if m else -1
            if m is None or nl < 0:
                del self._buf[:-128]  # keep the tail only: a header line is short
                return []
            self.header = (int(m.group(1)), int(m.group(2)), float(m.group(3)), int(m.group(4) or 1))
            del self._buf[: nl + 1]
        out: list[tuple[int, int]] = []
        buf = self._buf
        i = 0
        while len(buf) - i >= PACKET:
            if buf[i] != SYNC:
                i += 1
                continue
            p = buf[i : i + PACKET]
            if p[1] ^ p[2] ^ p[3] ^ p[4] != p[5]:
                self.bad += 1
                i += 1
                continue
            out.append((p[1] | p[2] << 8, p[3] | p[4] << 8))
            i += PACKET
        del buf[:i]
        return out


class SamplePlacer:
    """Puts packets on a gap-free sample grid: missing sequence numbers are interpolated and counted."""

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
def chain_response(
    f: np.ndarray, fs: float, oversample: int, lowpass_hz: float | None, highpass_hz: float | None
) -> np.ndarray:
    """Magnitude of what sits between the sensor and the samples we receive, at frequencies f (Hz):
    the Arduino's average of `oversample` conversions taken 1/(fs*oversample) apart, the first-order RC low-pass in
    front of the pin and the first-order high-pass of the AC coupling. All three are known formulas, not fitted."""
    mag = np.ones_like(f, dtype=float)
    if oversample > 1:
        x = np.pi * f / (fs * oversample)
        s = np.abs(np.sin(x))
        safe = s > 1e-12
        mag *= np.where(safe, np.abs(np.sin(oversample * x)) / (oversample * np.where(safe, s, 1.0)), 1.0)
    if lowpass_hz:
        mag = mag / np.sqrt(1.0 + (f / lowpass_hz) ** 2)
    if highpass_hz:
        ratio = f / highpass_hz
        mag = mag * ratio / np.sqrt(1.0 + ratio**2)
    return mag


def equalize(
    x: np.ndarray, fs: float, oversample: int, lowpass_hz: float | None, highpass_hz: float | None
) -> np.ndarray:
    """Divide the known chain response out of x (n, 1) inside the velocity band, so amplitudes read true there.

    Magnitude only (zero phase): RMS, displacement and spectrum come out right, the waveform keeps the small phase
    shift of the analog parts. Outside the band nothing is changed (no boost of noise)."""
    if oversample <= 1 and not lowpass_hz and not highpass_hz:
        return x
    n = len(x)
    spec = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1.0 / fs)
    band = (f >= DEFAULT_PARAMS.band_low_hz) & (f <= min(DEFAULT_PARAMS.band_high_hz, 0.9 * fs / 2))
    gain = np.ones_like(f)
    gain[band] = 1.0 / chain_response(f[band], fs, oversample, lowpass_hz, highpass_hz)
    return np.fft.irfft(spec * gain[:, None], n=n, axis=0)


# ---------------- signal ----------------
def _peak_amp(freqs: np.ndarray, amp: np.ndarray, hz: float) -> float:
    m = np.abs(freqs - hz) <= PEAK_TOLERANCE_HZ
    return float(amp[m].max()) if m.any() else 0.0


def compute_hs_frame(
    counts: np.ndarray,
    fs: float,
    max_counts: int,
    vref: float,
    cfg: dict[str, Any],
    setup: dict[str, Any],
    levels: deque[float],
    elapsed_s: float,
    drop_pct: float,
    now: datetime | None = None,
    oversample: int = 1,
) -> dict[str, Any] | None:
    """The last seconds of ADC counts (one channel, uniform at fs) -> HsFrame dict (camelCase, contracts/openapi.yaml).

    Same velocity chain as the MPU-6050 view (band 10-250 Hz, edges trimmed) so the numbers compare directly.
    Returns None while there is too little signal.
    """
    n3 = int(WAVE_SECONDS * fs)
    if len(counts) < n3 + 2 * int(0.5 * fs) + 1:
        return None
    # A sample is the sum of `oversample` conversions, each 0..1023 (max_counts = oversample * 1023)
    volts = counts * vref / (oversample * (max_counts // oversample + 1))
    value = to_value(volts, cfg)[:, None]
    lp, hp = cfg.get("lowpass_hz"), cfg.get("highpass_hz")
    if cfg["quantity"] == "accel_g":
        acc = equalize((value - value.mean()) * GRAVITY_MS2, fs, oversample, lp, hp)  # m/s^2, DC bias removed
        vel_full = to_velocity_mms(acc, fs)
        disp_full = to_displacement_um(acc, fs)
    else:  # velocity output in mm/s
        value = equalize(value, fs, oversample, lp, hp)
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
        "clipping": bool(window.min() <= 0 or window.max() >= max_counts),
        "sampleRateHz": float(fs),
        "adcBits": int(max_counts).bit_length(),
        "correction": {"oversample": int(oversample), "lowpassHz": lp, "highpassHz": hp},
        "waveform": {"t": t, "v": wave.tolist()},
        "spectrum": {"hz": grid_hz.tolist(), "v": spec.tolist()},
        "peaks": peaks,
        "at": (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
    }


# ---------------- serial port ----------------
class Port(Protocol):
    def read(self, timeout: float) -> bytes: ...
    def write(self, data: bytes) -> None: ...
    def close(self) -> None: ...


class SerialPort:
    """Raw 8N1 port through termios (Linux). Opening it resets an Arduino Uno."""

    def __init__(self, path: str, baud: int = BAUD) -> None:
        try:
            import termios
            import tty

            self._fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            try:
                tty.setraw(self._fd)
                attrs = termios.tcgetattr(self._fd)
                speed = getattr(termios, f"B{baud}")
                attrs[4] = attrs[5] = speed
                attrs[2] |= termios.CLOCAL | termios.CREAD
                termios.tcsetattr(self._fd, termios.TCSANOW, attrs)
                termios.tcflush(self._fd, termios.TCIOFLUSH)
            except BaseException:
                os.close(self._fd)
                raise
        except (ImportError, AttributeError, OSError, ValueError) as exc:
            raise HsError("hs_unavailable") from exc

    def read(self, timeout: float) -> bytes:
        import select

        try:
            if not select.select([self._fd], [], [], timeout)[0]:
                return b""
            return os.read(self._fd, 4096)
        except BlockingIOError:
            return b""
        except OSError as exc:
            raise HsError("hs_unavailable") from exc  # unplugged

    def write(self, data: bytes) -> None:
        try:
            os.write(self._fd, data)
        except OSError as exc:
            raise HsError("hs_unavailable") from exc

    def close(self) -> None:
        try:
            os.close(self._fd)
        except OSError:
            pass


# ---------------- session ----------------
class HsMeasurer:
    def __init__(
        self,
        config: HsConfigStore,
        port_factory: Callable[[], Port],
        window_s: float = 6.0,
        idle_timeout_s: float = 30.0,
        perf: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.config = config
        self._port_factory = port_factory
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

    def _handshake(self, port: Port, stop: threading.Event) -> tuple[PacketStream, list[tuple[int, int]]]:
        """Ask the Arduino to start until its header line arrives; also returns packets read along with it."""
        stream = PacketStream()
        deadline = self._perf() + CONNECT_S
        pending: list[tuple[int, int]] = []
        while stream.header is None and not stop.is_set():
            if self._perf() > deadline:
                raise HsError("hs_unavailable")
            port.write(b"S")  # repeated: an Uno that was still booting missed the first one
            pending += stream.feed(port.read(0.5))
        return stream, pending

    def _run(self, stop: threading.Event) -> None:
        port = None
        try:
            cfg = validate_config(self.config.load())
            port = self._port_factory()
            stream, packets = self._handshake(port, stop)
            if stream.header is None:
                return
            fs, max_counts, vref, oversample = stream.header
            if fs <= 0 or max_counts <= 0 or vref <= 0:
                raise HsError("hs_unavailable")
            placer = SamplePlacer(int(self._window_s * fs * 1.1))
            levels: deque[float] = deque(maxlen=LEVEL_HISTORY)
            since_frame, last_data = 0, self._perf()
            self._set(stop, state="running")
            while not stop.is_set():
                for seq, value in packets:
                    since_frame += placer.add(seq, value)
                if packets:
                    last_data = self._perf()
                elif self._perf() - last_data > NO_DATA_S:
                    raise HsError("hs_unavailable")
                if since_frame >= fs:
                    since_frame -= int(fs)
                    with self._lock:
                        setup = dict(self._setup)
                    frame = compute_hs_frame(
                        np.array(placer.counts),
                        fs,
                        max_counts,
                        vref,
                        cfg,
                        setup,
                        levels,
                        placer.total / fs,
                        placer.drain_loss(),
                        oversample=oversample,
                    )
                    if frame is not None:
                        self._set(stop, frame=frame)
                    with self._lock:
                        stale = self._perf() - self._last_poll > self._idle
                    if stale:
                        break  # browser gone: release the port
                packets = stream.feed(port.read(0.2))
            self._set(stop, state="idle", frame=None)
        except HsError as exc:
            self._set(stop, state="error", message=exc.code, frame=None)
        except Exception as exc:  # noqa: BLE001 - never leak details; the type goes to the log
            log.error("reference sensor failed: %s", type(exc).__name__)
            self._set(stop, state="error", message="internal", frame=None)
        finally:
            if port is not None:
                try:
                    port.write(b"X")
                except HsError:
                    pass
                port.close()
