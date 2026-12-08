"""Recorder worker: records MPU-6050 vibration and appends it to a training CSV.

Run by the API as a fixed-argv child process (`python -m app.collect.recorder ...`), never through a shell.
Based on prototype/collect_data.py (verified on the real Pi); the processing is shared with live prediction
(app.analysis.preprocess).

Two steps, because calibration needs the machine OFF and the sensor still, while recording needs it ON:
  1. calibrate  -> prints state `waiting`
  2. reads one line from stdin: `record` starts recording, anything else / EOF cancels

Output CSV (appended, one sample_id per recording): timestamp, vx_mms, vy_mms, vz_mms, sample_id, label
Sidecar `<csv>.meta.jsonl` has one JSON line per recording (rate, failed reads, RMS, clock flag).
Progress is reported on stdout as `@@VIMPAC {json}` lines; nothing else is parsed by the API.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from app.analysis.preprocess import (
    GRAVITY_MS2 as G,
)
from app.analysis.preprocess import (
    estimate_gravity,
    load_noise_profile,
    prepare_accel,
    preprocess,
    rotation_to_gravity,
    save_noise_profile,
    to_dynamic,
)

PREFIX = "@@VIMPAC "
I2C_BUS, ADDR = 1, 0x68
PWR_MGMT_1, SMPLRT_DIV, CONFIG, GYRO_CONFIG, ACCEL_CONFIG, ACCEL_XOUT_H = 0x6B, 0x19, 0x1A, 0x1B, 0x1C, 0x3B
ACCEL_SCALE = 16384.0  # +/-2 g
GYRO_SCALE = 131.0  # LSB per deg/s at +/-250 deg/s (GYRO_CONFIG FS_SEL=0)
GYRO_RANGE_DPS = 250.0
SENSOR_RATE = 1000.0  # DLPF off -> 8 kHz base, SMPLRT_DIV=7 -> 1 kHz
MIN_DURATION = 5.0
MAX_ERROR_RATIO = 0.02  # failed I2C reads
MIN_COVERAGE = 0.90  # samples obtained / samples expected
PROFILE_NAME = "noise_profile.npz"
# The Pi has no RTC: an unsynced clock usually reads earlier than this build date (2025-01-01)
CLOCK_PLAUSIBLE_AFTER = 1735689600
NAME_RE = re.compile(r"[^A-Za-z0-9._-]")


class RecorderError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def safe_csv_name(raw: str | None, fallback: str = "vibration_data") -> str:
    name = NAME_RE.sub("_", os.path.basename(str(raw or "").strip())).lstrip(".")[:80]
    if not name or name.lower() == "csv":
        name = fallback
    if not name.lower().endswith(".csv"):
        name = name[: 80 - 4] + ".csv"
    return name


def emit(event: str, **fields: Any) -> None:
    print(PREFIX + json.dumps({"event": event, **fields}), flush=True)


# ---------------- hardware (smbus2 imported lazily so the rest runs on any PC) ----------------
def open_sensor() -> Any:
    try:
        import smbus2

        bus = smbus2.SMBus(I2C_BUS)
        bus.write_byte_data(ADDR, PWR_MGMT_1, 0)
        time.sleep(0.1)
        bus.write_byte_data(ADDR, SMPLRT_DIV, 7)
        bus.write_byte_data(ADDR, CONFIG, 0x00)  # DLPF off, accel bandwidth ~260 Hz
        bus.write_byte_data(ADDR, ACCEL_CONFIG, 0x00)
        bus.write_byte_data(ADDR, GYRO_CONFIG, 0x00)  # +/-250 deg/s (the reset value, written to be explicit)
        return bus
    except (ImportError, OSError) as exc:
        raise RecorderError("sensor_unavailable") from exc


def _to_ms2(block: list[int]) -> list[float]:
    out = []
    for i in range(0, len(block), 2):
        v = (block[i] << 8) | block[i + 1]
        out.append((v - 65536 if v > 32767 else v) / ACCEL_SCALE * G)
    return out


def read_accel(bus: Any) -> list[float] | None:
    try:
        return _to_ms2(bus.read_i2c_block_data(ADDR, ACCEL_XOUT_H, 6))
    except OSError:
        return None


def _signed(hi: int, lo: int) -> int:
    v = (hi << 8) | lo
    return v - 65536 if v > 32767 else v


def read_motion(bus: Any) -> tuple[list[float], list[float]] | None:
    """Accel (m/s^2) and gyro (deg/s) in one 14-byte burst (accel 6, temperature 2, gyro 6).

    One burst keeps both from the same sample instant; it takes ~2.3x the bus time of read_accel, so the
    achievable rate is lower (see docs/hardware-checklist.md); timestamps are recorded, not assumed.
    """
    try:
        b = bus.read_i2c_block_data(ADDR, ACCEL_XOUT_H, 14)
    except OSError:
        return None
    if len(b) < 14:
        return None
    return _to_ms2(b[:6]), [_signed(b[i], b[i + 1]) / GYRO_SCALE for i in (8, 10, 12)]


def calibrate(bus: Any, seconds: float = 3.0, max_std: float | None = 0.35) -> tuple[np.ndarray, np.ndarray]:
    """Rotation that maps measured gravity onto +Z, and the rotated gravity vector.

    max_std: recording needs the machine OFF, so a noisy start is rejected. Live measuring starts on a running
    machine and passes None: the mean over a few seconds still gives the gravity direction.
    """
    samples, end = [], time.perf_counter() + seconds
    while time.perf_counter() < end:
        s = read_accel(bus)
        if s:
            samples.append(s)
        time.sleep(0.001)
    if len(samples) < 0.15 * seconds * SENSOR_RATE:
        raise RecorderError("sensor_unavailable")
    cal = np.asarray(samples)
    # Levelling ignores spikes (I2C glitches, a knock): they would tilt the axes for the whole session.
    g, keep = estimate_gravity(cal)
    if max_std is not None and cal[keep].std(axis=0).max() > max_std:  # moved or noisy: machine OFF, sensor still
        raise RecorderError("calibration_failed")
    rot = rotation_to_gravity(g)
    return rot, rot @ g


def record_poll(bus: Any, duration: float) -> tuple[np.ndarray, np.ndarray, int]:
    ts, raw, errors = [], [], 0
    period = 1.0 / SENSOR_RATE
    t0 = time.perf_counter()
    next_t = t0
    while time.perf_counter() - t0 < duration:
        s = read_accel(bus)
        if s is None:
            errors += 1
        else:
            ts.append(time.perf_counter() - t0)
            raw.append(s)
        next_t += period
        delay = next_t - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
        else:
            next_t = time.perf_counter()
    return np.array(ts), np.array(raw), errors


# ---------------- saving ----------------
def next_sample_id(meta_path: Path) -> int:
    last = 0
    if meta_path.is_file():
        with meta_path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    last = max(last, int(json.loads(line)["sample_id"]))
                except (ValueError, KeyError):
                    pass
    return max(int(time.time()), last + 1)  # never repeats even if the Pi clock jumps backwards


def append_csv(path: Path, rows: list[tuple[Any, ...]]) -> None:
    new = not path.is_file()
    with path.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["timestamp", "vx_mms", "vy_mms", "vz_mms", "sample_id", "label"])
        w.writerows(rows)


# ---------------- main flow ----------------
def run(args: argparse.Namespace) -> None:
    label = re.sub(r"[^A-Za-z0-9_-]", "_", args.label.strip().lower())[:32] or "unspecified"
    if args.duration < MIN_DURATION:
        raise RecorderError("internal")
    out_dir = Path(args.dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / safe_csv_name(args.filename)
    profile_path = out_dir / PROFILE_NAME
    is_noise = label in ("noise", "noise_profile")

    emit("state", state="calibrating")
    bus = open_sensor()
    try:
        rot, g_world = calibrate(bus)
        emit("state", state="waiting")
        if sys.stdin.readline().strip() != "record":
            raise RecorderError("cancelled")
        emit("state", state="recording")
        t_wall = time.perf_counter()
        ts, raw, errors = record_poll(bus, args.duration)
        wall = time.perf_counter() - t_wall
    finally:
        bus.close()

    emit("state", state="saving")
    expected = args.duration * SENSOR_RATE
    coverage = len(raw) / expected
    achieved = len(raw) / wall
    if errors > MAX_ERROR_RATIO * (len(raw) + errors) or coverage < MIN_COVERAGE:
        raise RecorderError("quality_rejected")  # never save a corrupted recording

    acc = to_dynamic(raw, rot, g_world)
    acc, fs = prepare_accel(acc, SENSOR_RATE, args.fs, ts=ts)
    if is_noise:
        save_noise_profile(profile_path, acc, fs)
        emit("done", result=None)
        return

    profile = load_noise_profile(profile_path) if profile_path.is_file() else None
    t, vel = preprocess(acc, fs, profile)
    rms = [float(np.sqrt(np.mean(vel[:, i] ** 2))) for i in range(3)]
    meta_path = Path(str(csv_path) + ".meta.jsonl")
    sid = next_sample_id(meta_path)
    rows = [
        (f"{t[i]:.4f}", f"{vel[i, 0]:.4f}", f"{vel[i, 1]:.4f}", f"{vel[i, 2]:.4f}", sid, label) for i in range(len(t))
    ]
    append_csv(csv_path, rows)
    meta = {
        "sample_id": sid,
        "label": label,
        "machine": args.machine or None,
        "file": csv_path.name,
        "duration_s": args.duration,
        "rows": len(rows),
        "saved_rate_hz": fs,
        "achieved_rate_hz": round(achieved, 1),
        "failed_reads": errors,
        "coverage": round(coverage, 4),
        "denoise": profile is not None,
        "rms_mms": [round(x, 4) for x in rms],
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z",
        "clock_plausible": time.time() > CLOCK_PLAUSIBLE_AFTER,
    }
    with meta_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(meta) + "\n")
    emit("done", result=meta)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--label", required=True)
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--filename", default="")
    ap.add_argument("--machine", default="")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--fs", type=float, default=1000.0)
    args = ap.parse_args(argv)
    try:
        run(args)
    except RecorderError as exc:
        emit("error", message=exc.code)
        return 3 if exc.code == "cancelled" else 2
    except Exception:  # noqa: BLE001 - report a code only, never a traceback or a path
        emit("error", message="internal")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
