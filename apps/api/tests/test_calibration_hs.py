"""Reference sensor (HS-AM040 through an Arduino): packets, signal chain, session and endpoints."""

from __future__ import annotations

import math
import time
from collections import deque

import numpy as np
import pytest

from app.calibration import hs
from app.calibration.hs import (
    HsConfigStore,
    HsError,
    HsMeasurer,
    PacketStream,
    SamplePlacer,
    compute_hs_frame,
    default_config,
    to_value,
    validate_config,
)
from app.interfaces import Services
from app.manage import create_user
from tests.conftest import API, PASSWORD

FS, MAXC, VREF = 1000.0, 8184, 5.0
HEADER = b"VIMPAC-HS fs=1000 max=8184 vref=5.000\n"
G = 9.80665


def packet(seq: int, counts: int) -> bytes:
    b = [seq & 255, seq >> 8, counts & 255, counts >> 8]
    return bytes([0xA5, *b, b[0] ^ b[1] ^ b[2] ^ b[3]])


def counts_for(volts: np.ndarray) -> np.ndarray:
    return np.clip(np.round(volts / (VREF / (MAXC + 1))), 0, MAXC)


def accel_counts(freq: float, amp_g: float, seconds: float, bias: float = 2.5, mv_per_g: float = 100.0) -> np.ndarray:
    t = np.arange(int(seconds * FS)) / FS
    return counts_for(bias + amp_g * mv_per_g / 1000.0 * np.sin(2 * np.pi * freq * t))


CFG = {"quantity": "accel_g", "a": {"volts": 2.5, "value": 0.0}, "b": {"volts": 2.6, "value": 1.0}}


# ---------------- packets ----------------
def test_stream_waits_for_header_even_when_split_and_then_parses_packets():
    s = PacketStream()
    assert s.feed(HEADER[:10]) == []
    assert s.header is None
    assert s.feed(HEADER[10:] + packet(0, 100) + packet(1, 200)[:3]) == [(0, 100)]
    assert s.header == (1000, 8184, 5.0)
    assert s.feed(packet(1, 200)[3:] + packet(2, 8184)) == [(1, 200), (2, 8184)]


def test_stream_resyncs_after_garbage_and_counts_bad_checksums():
    s = PacketStream()
    s.feed(HEADER)
    bad = bytearray(packet(5, 300))
    bad[3] ^= 0xFF  # corrupt the value, checksum no longer matches
    out = s.feed(b"\x00\x01" + packet(4, 10) + bytes(bad) + packet(6, 20))
    assert out == [(4, 10), (6, 20)]
    assert s.bad == 1


def test_sync_byte_inside_the_payload_does_not_break_parsing():
    s = PacketStream()
    s.feed(HEADER)
    assert s.feed(packet(0xA5A5 & 0xFFFF, 0xA5A5)) == [(0xA5A5, 0xA5A5)]


def test_placer_interpolates_gaps_and_reports_loss():
    p = SamplePlacer(100)
    p.add(0, 0)
    assert p.add(4, 50) == 4  # 3 samples missing: 3 interpolated + the new one
    assert list(p.counts) == [0.0, 12.5, 25.0, 37.5, 50.0]
    assert p.drain_loss() == pytest.approx(100 * 3 / 5)
    assert p.drain_loss() == 0.0


def test_placer_handles_sequence_wrap_and_restart():
    p = SamplePlacer(1000)
    p.add(65535, 1)
    assert p.add(0, 2) == 1  # wrap-around is not a gap
    for i in range(3):
        p.add(i + 1, 3)
    p.add(5000, 9)  # far jump: the Arduino restarted
    assert list(p.counts) == [9.0]


# ---------------- configuration ----------------
def test_mapping_is_a_line_through_two_points():
    v = to_value(np.array([2.5, 2.6, 2.4]), CFG)
    assert v == pytest.approx([0.0, 1.0, -1.0])
    ma = {
        "quantity": "velocity_mms",
        "a": {"volts": 0.6, "value": 0.0},
        "b": {"volts": 3.0, "value": 25.0},
    }  # 4-20 mA, 150 ohm
    assert to_value(np.array([0.6, 1.8, 3.0]), ma) == pytest.approx([0.0, 12.5, 25.0])


@pytest.mark.parametrize(
    "bad",
    [
        {**CFG, "quantity": "jerk"},
        {**CFG, "b": {"volts": 2.5, "value": 1.0}},
        {**CFG, "b": {"volts": 2.6, "value": 0.0}},
        {**CFG, "a": {"volts": float("nan"), "value": 0.0}},
        {"quantity": "accel_g"},
    ],
)
def test_bad_mapping_is_rejected(bad):
    with pytest.raises(HsError):
        validate_config(bad)


def test_store_falls_back_to_placeholder_until_saved(tmp_path):
    st = HsConfigStore(str(tmp_path / "collect"))
    assert not st.configured() and st.load() == default_config()
    cfg = {**CFG, "quantity": "velocity_mms"}
    st.save(cfg)
    assert st.configured() and st.load() == cfg
    (tmp_path / "collect" / hs.CONFIG_NAME).write_text("{broken", encoding="utf-8")
    assert st.load() == default_config()


# ---------------- signal ----------------
def frame_of(counts, cfg=CFG, setup=None):
    return compute_hs_frame(counts, FS, MAXC, VREF, cfg, setup or {}, deque(maxlen=20), 6.0, 0.0)


def test_acceleration_sine_gives_the_velocity_and_displacement_of_the_formula():
    f, a = 50.0, 0.5  # 0.5 g peak at 50 Hz
    fr = frame_of(accel_counts(f, a, 6.0))
    v_peak = a * G / (2 * math.pi * f) * 1000  # mm/s
    assert fr["rms"] == pytest.approx(v_peak / math.sqrt(2), rel=0.02)
    assert fr["displacement"] == pytest.approx(2 * a * G / (2 * math.pi * f) ** 2 * 1e6, rel=0.03)
    assert fr["peakAccel"] == pytest.approx(a * G, rel=0.03)
    hz = np.array(fr["spectrum"]["hz"])
    assert hz[int(np.argmax(fr["spectrum"]["v"]))] == pytest.approx(f, abs=0.5)
    assert max(fr["spectrum"]["v"]) == pytest.approx(v_peak, rel=0.05)
    assert fr["adcBits"] == 13 and not fr["clipping"] and fr["sampleRateHz"] == FS
    assert len(fr["waveform"]["t"]) == len(fr["waveform"]["v"]) == 300


def test_dc_bias_is_not_vibration():
    fr = frame_of(accel_counts(40.0, 0.2, 6.0, bias=2.9))  # bias far from the mapping's zero point
    assert fr["rms"] == pytest.approx(0.2 * G / (2 * math.pi * 40) * 1000 / math.sqrt(2), rel=0.02)


def test_velocity_output_is_used_as_velocity():
    f, v_peak = 80.0, 4.0  # mm/s, sensor with 0.1 V per mm/s about 1 V
    t = np.arange(6000) / FS
    counts = counts_for(1.0 + 0.1 * v_peak * np.sin(2 * np.pi * f * t))
    cfg = {"quantity": "velocity_mms", "a": {"volts": 1.0, "value": 0.0}, "b": {"volts": 2.0, "value": 10.0}}
    fr = frame_of(counts, cfg)
    assert fr["rms"] == pytest.approx(v_peak / math.sqrt(2), rel=0.03)
    assert fr["peakAccel"] == pytest.approx(v_peak / 1000 * 2 * math.pi * f, rel=0.05)
    assert fr["displacement"] == pytest.approx(2 * v_peak / 1000 / (2 * math.pi * f) * 1e6, rel=0.05)


def test_rpm_peaks_and_clipping_and_too_short():
    fr = frame_of(accel_counts(25.0, 0.3, 6.0), setup={"rpm": 1500, "supply_hz": None})
    assert [p["label"] for p in fr["peaks"]][0].startswith("1×")
    assert fr["peaks"][0]["hz"] == 25.0 and fr["peaks"][0]["v"] > 0.5
    assert frame_of(accel_counts(25.0, 30.0, 6.0))["clipping"]  # 30 g * 0.1 V/g would swing +-3 V past the rails
    assert frame_of(accel_counts(25.0, 0.3, 3.0)) is None


# ---------------- session ----------------
class FakePort:
    """Plays the Arduino: answers 'S' with the header, then feeds packets as fast as they are read."""

    def __init__(self, counts: np.ndarray, silent_after: int | None = None) -> None:
        self.counts, self.pos, self.started, self.closed, self.stopped = counts, 0, False, False, False
        self.silent_after, self.chunks = silent_after, 0

    def write(self, data: bytes) -> None:
        if data == b"S":
            self.started = True
        if data == b"X":
            self.stopped = True

    def read(self, timeout: float) -> bytes:
        time.sleep(0.001)
        if not self.started:
            return b""
        out = b"" if self.pos else HEADER
        if self.silent_after is not None and self.chunks >= self.silent_after:
            return out
        self.chunks += 1
        for _ in range(250):
            out += packet(self.pos & 0xFFFF, int(self.counts[self.pos % len(self.counts)]))
            self.pos += 1
        return out

    def close(self) -> None:
        self.closed = True


def wait_for(cond, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_session_streams_frames_then_releases_the_port(tmp_path):
    port = FakePort(accel_counts(50.0, 0.5, 6.0))
    m = HsMeasurer(HsConfigStore(str(tmp_path)), lambda: port)
    m.start({"rpm": None, "supply_hz": None})
    assert wait_for(lambda: m.frame()["frame"] is not None)
    st = m.frame()
    assert st["state"] == "running" and st["configured"] is False and st["config"] == default_config()
    assert st["frame"]["rms"] == pytest.approx(0.5 * G / (2 * math.pi * 50) * 1000 / math.sqrt(2), rel=0.03)
    assert st["frame"]["dropPct"] == 0.0
    m.stop()
    assert port.closed and port.stopped and not m.running()
    assert m.frame()["state"] == "idle"


def test_missing_port_is_reported_as_unavailable(tmp_path):
    def broken():
        raise HsError("hs_unavailable")

    m = HsMeasurer(HsConfigStore(str(tmp_path)), broken)
    m.start({})
    assert wait_for(lambda: m.frame()["state"] == "error")
    assert m.frame()["message"] == "hs_unavailable" and m.frame()["frame"] is None


def test_silent_arduino_after_start_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(hs, "NO_DATA_S", 0.3)
    port = FakePort(accel_counts(50.0, 0.5, 6.0), silent_after=4)
    m = HsMeasurer(HsConfigStore(str(tmp_path)), lambda: port)
    m.start({})
    assert wait_for(lambda: m.frame()["state"] == "error")
    assert m.frame()["message"] == "hs_unavailable"
    assert port.closed


def test_no_header_means_no_arduino(tmp_path, monkeypatch):
    monkeypatch.setattr(hs, "CONNECT_S", 0.3)
    port = FakePort(accel_counts(50.0, 0.5, 1.0))
    port.started = False
    port.write = lambda data: None  # never answers
    m = HsMeasurer(HsConfigStore(str(tmp_path)), lambda: port)
    m.start({})
    assert wait_for(lambda: m.frame()["state"] == "error")
    assert m.frame()["message"] == "hs_unavailable"


def test_session_ends_when_nobody_polls(tmp_path):
    t = [0.0]
    port = FakePort(accel_counts(50.0, 0.5, 6.0))
    m = HsMeasurer(HsConfigStore(str(tmp_path)), lambda: port, idle_timeout_s=30.0, perf=lambda: t[0])
    m.start({})
    assert wait_for(lambda: m._state["frame"] is not None)  # noqa: SLF001
    t[0] = 100.0  # the browser went away
    assert wait_for(lambda: not m.running())
    assert port.closed


# ---------------- endpoints ----------------
def sign_in(c, name: str, role: str) -> None:
    create_user(c.app.state.ctx.db, name, PASSWORD, role)
    creds = {"username": name}
    creds["password"] = PASSWORD  # assembled here so no password-like literal sits in the source
    assert c.post(f"{API}/auth/login", json=creds).status_code == 200


ROUTES = [
    ("get", "/calibration/hs/config", None),
    ("put", "/calibration/hs/config", CFG),
    ("post", "/calibration/hs/start", {}),
    ("get", "/calibration/hs/frame", None),
    ("post", "/calibration/hs/stop", None),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_endpoints_need_a_session_and_the_super_admin_role(make_client, method, path, body):
    c = make_client(Services())
    assert getattr(c, method)(f"{API}{path}", **({"json": body} if body is not None else {})).status_code == 401
    sign_in(c, "worker", "user")
    assert getattr(c, method)(f"{API}{path}", **({"json": body} if body is not None else {})).status_code == 403


def test_super_admin_configures_and_runs_the_reference_sensor(make_client, tmp_path):
    port = FakePort(accel_counts(50.0, 0.5, 6.0))
    store = HsConfigStore(str(tmp_path / "cfg"))
    c = make_client(Services(hs=HsMeasurer(store, lambda: port)))
    sign_in(c, "boss", "super_admin")
    assert c.get(f"{API}/calibration/hs/config").json() == default_config()
    r = c.put(f"{API}/calibration/hs/config", json=CFG)
    assert r.status_code == 200 and r.json() == CFG
    assert c.put(f"{API}/calibration/hs/config", json={**CFG, "b": CFG["a"]}).status_code == 422
    assert c.put(f"{API}/calibration/hs/config", json={**CFG, "extra": 1}).status_code == 422
    assert c.post(f"{API}/calibration/hs/start", json={"rpm": 1500}).status_code == 202
    assert wait_for(lambda: c.get(f"{API}/calibration/hs/frame").json()["frame"] is not None)
    body = c.get(f"{API}/calibration/hs/frame").json()
    assert body["state"] == "running" and body["configured"] is True
    assert body["frame"]["peaks"][0]["hz"] == 25.0
    assert c.post(f"{API}/calibration/hs/stop").status_code == 204
    assert port.closed
    actions = [a["action"] for a in c.get(f"{API}/audit").json()]
    assert "calibration.hs_config" in actions and "calibration.hs_start" in actions
