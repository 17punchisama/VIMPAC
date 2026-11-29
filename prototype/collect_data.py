"""Record MPU-6050 vibration on the Pi and append it to a training CSV.

Output CSV (appended, one `sample_id` per recording) is exactly what train_all.py /
predict_onnx.py read:  timestamp, vx_mms, vy_mms, vz_mms, sample_id, label
A sidecar `<csv>.meta.jsonl` stores per-recording quality info (true rate, failed reads, RMS...).

Examples
  python collect_data.py --label noise  --duration 30          # motor OFF, builds noise_profile.npz
  python collect_data.py --label normal --duration 30 --out run1.csv
  python collect_data.py --label unbalance --duration 30 --out run1.csv --fifo

Differences from the original logger
  * processing (gravity rotation, denoise, velocity, trim) is plain numpy, importable without a sensor
  * velocity band stops at 250 Hz (MPU-6050 accel bandwidth ~260 Hz) instead of 0.9 x Nyquist
  * optional --fifo mode: hardware-timed samples, no Python timing jitter, no interpolation
  * bad recordings (too many failed reads / gaps / FIFO overflow) are rejected, not saved
  * no ENTER prompts with --yes, no plot window unless --plot, meta file with quality + clock flag
  * sample_id never repeats even if the Pi clock (no RTC) jumps backwards
"""
import argparse
import csv
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "apps", "api"))
from app.analysis.preprocess import (  # noqa: E402  shared with the API: same processing as live prediction
    GRAVITY_MS2 as G,
    load_noise_profile,
    prepare_accel,
    preprocess,
    rotation_to_gravity,
    save_noise_profile,
    to_dynamic,
)

NOISE_FLOOR_MMS = 0.15   # only used to normalise the optional FFT csv / the "machine off" hint


def fft_spectrum(v, fs, seg_sec=2.0):
    """Normalised Welch amplitude spectrum of one velocity axis (optional extra CSV / plot only)."""
    seg = int(seg_sec * fs)
    w = np.hanning(seg)
    mags = [np.abs(np.fft.rfft((v[s:s + seg] - v[s:s + seg].mean()) * w)) * (2.0 / w.sum())
            for s in range(0, len(v) - seg + 1, seg // 2)]
    rms = np.sqrt(np.mean(v ** 2))
    return np.fft.rfftfreq(seg, 1.0 / fs), np.mean(mags, axis=0) / max(rms, NOISE_FLOOR_MMS)

# ---------------- hardware ----------------
I2C_BUS, ADDR = 1, 0x68
PWR_MGMT_1, SMPLRT_DIV, CONFIG, ACCEL_CONFIG, ACCEL_XOUT_H = 0x6B, 0x19, 0x1A, 0x1C, 0x3B
FIFO_EN, USER_CTRL, FIFO_COUNT_H, FIFO_R_W = 0x23, 0x6A, 0x72, 0x74
ACCEL_SCALE = 16384.0           # +/-2 g
SENSOR_RATE = 1000.0            # DLPF off -> 8 kHz base, SMPLRT_DIV=7 -> 1 kHz; accel updates at 1 kHz

# ---------------- recording quality gates ----------------
MIN_DURATION = 5.0
MAX_ERROR_RATIO = 0.02          # failed I2C reads
MIN_COVERAGE = 0.90             # samples obtained / samples expected (poll mode)
HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_FILE = os.path.join(HERE, "noise_profile.npz")


# ===================================================================
# Sensor access (smbus2 imported lazily so the rest runs on any PC)
# ===================================================================
def open_sensor():
    import smbus2
    bus = smbus2.SMBus(I2C_BUS)
    bus.write_byte_data(ADDR, PWR_MGMT_1, 0)
    time.sleep(0.1)
    bus.write_byte_data(ADDR, SMPLRT_DIV, 7)    # 1 kHz sample rate (matters for FIFO mode)
    bus.write_byte_data(ADDR, CONFIG, 0x00)     # DLPF off, accel bandwidth ~260 Hz
    bus.write_byte_data(ADDR, ACCEL_CONFIG, 0x00)
    return bus


def _to_ms2(block):
    out = []
    for i in range(0, len(block), 2):
        v = (block[i] << 8) | block[i + 1]
        out.append((v - 65536 if v > 32767 else v) / ACCEL_SCALE * G)
    return out


def read_accel(bus):
    """One (ax, ay, az) in m/s^2 or None on I2C error."""
    try:
        return _to_ms2(bus.read_i2c_block_data(ADDR, ACCEL_XOUT_H, 6))
    except OSError:
        return None


def calibrate(bus, seconds=3.0):
    """Rotation matrix that maps measured gravity onto +Z, and the rotated gravity vector."""
    print("[1/4] Calibrating: keep the sensor FIRMLY STILL...", flush=True)
    samples, end = [], time.perf_counter() + seconds
    while time.perf_counter() < end:
        s = read_accel(bus)
        if s:
            samples.append(s)
        time.sleep(0.001)
    if len(samples) < 0.15 * seconds * SENSOR_RATE:
        raise RuntimeError("not enough valid calibration samples (I2C problem?)")
    cal = np.asarray(samples)
    if cal.std(axis=0).max() > 0.35:
        raise RuntimeError("sensor moved or is noisy during calibration; motor OFF, sensor still")
    rot = rotation_to_gravity(cal.mean(axis=0))
    return rot, rot @ cal.mean(axis=0)


def record_poll(bus, duration):
    """Software-timed polling. Returns (timestamps s, raw (n,3) sensor frame, failed reads)."""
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


def record_fifo(bus, duration):
    """Hardware-timed: the MPU writes one accel sample per 1 ms into its FIFO.
    Returns (None, raw (n,3), overflow_detected). Timestamps are sample index / rate."""
    want = int(duration * SENSOR_RATE)
    bus.write_byte_data(ADDR, USER_CTRL, 0x04)      # reset FIFO
    bus.write_byte_data(ADDR, FIFO_EN, 0x08)        # accel -> FIFO (6 bytes per sample)
    bus.write_byte_data(ADDR, USER_CTRL, 0x40)      # enable FIFO
    raw, overflow, t0 = [], False, time.perf_counter()
    try:
        while len(raw) < want:
            hi, lo = bus.read_i2c_block_data(ADDR, FIFO_COUNT_H, 2)
            count = (hi << 8) | lo
            if count >= 1008:                       # 1024-byte FIFO about to wrap
                overflow = True
                break
            n = min(count // 6, want - len(raw))
            while n > 0:
                k = min(n, 5)                       # smbus block read max 32 bytes
                blk = bus.read_i2c_block_data(ADDR, FIFO_R_W, 6 * k)
                raw += [_to_ms2(blk[i:i + 6]) for i in range(0, 6 * k, 6)]
                n -= k
            time.sleep(0.01)
    finally:
        bus.write_byte_data(ADDR, FIFO_EN, 0x00)
        bus.write_byte_data(ADDR, USER_CTRL, 0x00)
    return None, np.array(raw), overflow, time.perf_counter() - t0


# ===================================================================
# Saving
# ===================================================================
def next_sample_id(meta_path):
    last = 0
    if os.path.isfile(meta_path):
        with open(meta_path) as f:
            for line in f:
                try:
                    last = max(last, int(json.loads(line)["sample_id"]))
                except (ValueError, KeyError):
                    pass
    return max(int(time.time()), last + 1)


def append_csv(path, header, rows):
    new = not os.path.isfile(path)
    with open(path, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(header)
        w.writerows(rows)


def save_recording(path, t, vel, label, sample_id, fs, fft_csv):
    rows = [(f"{t[i]:.4f}", f"{vel[i, 0]:.4f}", f"{vel[i, 1]:.4f}", f"{vel[i, 2]:.4f}", sample_id, label)
            for i in range(len(t))]
    append_csv(path, ["timestamp", "vx_mms", "vy_mms", "vz_mms", "sample_id", "label"], rows)
    if fft_csv:
        specs = [fft_spectrum(vel[:, i], fs) for i in range(3)]
        f = specs[0][0]
        append_csv(path.replace(".csv", "_fft_spectrum.csv"),
                   ["freq_hz", "fft_vx_norm", "fft_vy_norm", "fft_vz_norm", "sample_id", "label"],
                   [(f"{f[i]:.2f}", *(f"{s[1][i]:.6f}" for s in specs), sample_id, label) for i in range(len(f))])


def plot(t, vel, label, path, rms):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(12, 8))
    for i, (n, c) in enumerate(zip("XYZ", ("red", "green", "blue"))):
        a1.plot(t, vel[:, i], color=c, alpha=0.8, label=f"{n} (RMS {rms[i]:.3f} mm/s)")
    a1.set_title(f"Velocity (mm/s) | {label}"); a1.set_xlabel("s"); a1.legend(); a1.grid(alpha=0.5)
    fs = 1.0 / (t[1] - t[0])
    for i, c in enumerate(("red", "green", "blue")):
        f, m = fft_spectrum(vel[:, i], fs)
        a2.plot(f, m, color=c, alpha=0.8)
    a2.set_xlim(0, 200); a2.set_xlabel("Hz"); a2.set_title("Normalised spectrum"); a2.grid(alpha=0.5)
    fig.tight_layout()
    out = path.replace(".csv", "_analysis_graph.png")
    fig.savefig(out, dpi=150)
    print(f"      graph: {out}")


# ===================================================================
# Main
# ===================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label")
    ap.add_argument("--duration", type=float, default=30.0, help="seconds (default 30; >=5)")
    ap.add_argument("--out", default="vibration_data.csv")
    ap.add_argument("--fs", type=float, default=1000.0, help="saved sample rate in Hz (default 1000)")
    ap.add_argument("--fifo", action="store_true", help="hardware-timed FIFO sampling (verify on your Pi first)")
    ap.add_argument("--no-denoise", action="store_true")
    ap.add_argument("--fft-csv", action="store_true", help="also write *_fft_spectrum.csv")
    ap.add_argument("--plot", action="store_true", help="save a PNG graph")
    ap.add_argument("--yes", action="store_true", help="do not wait for ENTER before recording")
    a = ap.parse_args()

    label = (a.label or input("Label (normal, unbalance, looseness, ..., or noise): ")).strip() or "unspecified"
    if a.duration < MIN_DURATION:
        sys.exit(f"duration must be >= {MIN_DURATION:.0f} s")
    path = a.out if a.out.lower().endswith(".csv") else a.out + ".csv"
    if not os.path.isabs(path):
        path = os.path.join(HERE, path)
    is_noise = label.lower() in ("noise", "noise_profile")

    bus = open_sensor()
    try:
        rot, g_world = calibrate(bus)
        print(f"      gravity after rotation: {np.round(g_world, 3)} m/s^2 (Z up)")
        if not a.yes:
            input("Press ENTER to start recording...")
        print(f"[2/4] Recording {a.duration:.0f} s ({'FIFO' if a.fifo else 'polling'})...", flush=True)
        t_wall = time.perf_counter()
        if a.fifo:
            _, raw, overflow, wall = record_fifo(bus, a.duration)
            errors, ts = 0, None
        else:
            ts, raw, errors = record_poll(bus, a.duration)
            overflow, wall = False, time.perf_counter() - t_wall
    finally:
        bus.close()

    # ---- quality gates: never save a corrupted recording ----
    expected = a.duration * SENSOR_RATE
    coverage = len(raw) / expected
    achieved = len(raw) / wall
    print(f"      {len(raw)} samples, achieved rate {achieved:.0f} Hz, failed reads {errors}")
    if overflow:
        sys.exit("[REJECTED] FIFO overflow: reads were too slow. Try polling mode or I2C 400 kHz.")
    if errors > MAX_ERROR_RATIO * (len(raw) + errors) or coverage < MIN_COVERAGE:
        sys.exit(f"[REJECTED] coverage {coverage:.0%}, failed reads {errors}. Set "
                 "dtparam=i2c_arm_baudrate=400000 in /boot/firmware/config.txt or use --fifo.")

    acc = to_dynamic(raw, rot, g_world)
    if ts is not None:
        gap = float(np.max(np.diff(ts))) * 1000
        print(f"      largest gap between samples: {gap:.1f} ms (interpolated onto a {a.fs:.0f} Hz grid)")
    acc, fs = prepare_accel(acc, SENSOR_RATE, a.fs, ts=ts)

    if is_noise:
        save_noise_profile(PROFILE_FILE, acc, fs)
        print(f"[DONE] noise profile saved to {PROFILE_FILE}. Now record real data.")
        return

    profile = None
    if not a.no_denoise and os.path.isfile(PROFILE_FILE):
        profile = load_noise_profile(PROFILE_FILE)
        print("      noise subtraction ON")
    else:
        print("      noise subtraction OFF (no profile or --no-denoise)")

    t, vel = preprocess(acc, fs, profile)
    rms = [float(np.sqrt(np.mean(vel[:, i] ** 2))) for i in range(3)]
    print(f"[3/4] Velocity RMS X={rms[0]:.3f} Y={rms[1]:.3f} Z={rms[2]:.3f} mm/s")
    if max(rms) < NOISE_FLOOR_MMS * 1.5:
        print("      NOTE: RMS near sensor noise floor -> machine probably OFF; label accordingly.")

    meta_path = path + ".meta.jsonl"
    sid = next_sample_id(meta_path)
    save_recording(path, t, vel, label, sid, fs, a.fft_csv)
    with open(meta_path, "a") as fh:
        fh.write(json.dumps({
            "sample_id": sid, "label": label, "file": os.path.basename(path), "duration_s": a.duration,
            "saved_rate_hz": fs, "achieved_rate_hz": round(achieved, 1), "mode": "fifo" if a.fifo else "poll",
            "failed_reads": errors, "coverage": round(coverage, 4), "denoise": profile is not None,
            "rms_mms": [round(x, 4) for x in rms],
            "clock_plausible": time.time() > 1735689600,  # Pi has no RTC: sample_id may not be a real time
        }) + "\n")
    print(f"[4/4] saved {len(t)} rows to {path} (sample_id {sid}, label '{label}')")
    if a.plot:
        plot(t, vel, label, path, rms)


if __name__ == "__main__":
    main()
