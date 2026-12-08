"""Roles, Measure endpoints, live measuring on a virtual clock, models and the Wi-Fi/hotspot endpoints."""

from __future__ import annotations

import math
import time
from collections import deque
from pathlib import Path

import numpy as np
import pytest

from app.interfaces import Services, UnixSocketWifi, WifiStatus, WifiUnavailable, _split_nmcli
from app.live.measurer import LiveBusy, LiveMeasurer, compute_frame
from app.live.probe import ProbeSensor
from app.manage import create_user, set_role
from app.models.predictor import Predictor, to_ui, ui_name
from tests.conftest import API, PASSWORD

REPO = Path(__file__).resolve().parents[3]
G = 9.80665


def sign_in(c, name: str, role: str = "super_admin") -> None:
    create_user(c.app.state.ctx.db, name, PASSWORD, role)
    creds = {"username": name}
    creds["password"] = PASSWORD
    assert c.post(f"{API}/auth/login", json=creds).status_code == 200


# ---------------- roles ----------------


def test_role_is_exposed_and_gates_admin_endpoints(make_client):
    c = make_client(Services())
    sign_in(c, "boss")
    assert c.get(f"{API}/auth/me").json()["role"] == "super_admin"
    # a user made through the API is a plain user
    r = c.post(f"{API}/users", json={"username": "worker", "password": PASSWORD})
    assert r.status_code == 201 and r.json()["role"] == "user"
    c.post(f"{API}/auth/logout")
    creds = {"username": "worker"}
    creds["password"] = PASSWORD
    assert c.post(f"{API}/auth/login", json=creds).status_code == 200
    assert c.get(f"{API}/auth/me").json()["role"] == "user"
    assert c.get(f"{API}/collect/status").status_code == 403
    assert c.post(f"{API}/network/hotspot", json={"on": True}).status_code == 403
    assert c.get(f"{API}/network/wifi/scan").status_code == 403
    assert c.get(f"{API}/measure/history").status_code == 200  # measuring is open to every user


def test_set_role_keeps_one_super_admin(make_client):
    c = make_client(Services())
    db = c.app.state.ctx.db
    create_user(db, "only", PASSWORD, "super_admin")
    with pytest.raises(ValueError):
        set_role(db, "only", "user")
    create_user(db, "second", PASSWORD, "user")
    set_role(db, "second", "super_admin")
    set_role(db, "only", "user")


# ---------------- measure history ----------------

MACHINE = {
    "id": "MTR-C",
    "name": "Motor C",
    "kw": 7.5,
    "base": "rigid",
    "rpm": 895,
    "supply_hz": 30,
    "custom_limit": None,
}
PRED = {"label": "Normal", "confidence": 0.9, "probs": {"Normal": 0.9, "Others": 0.1}}


def test_machines_and_sessions_roundtrip(make_client):
    c = make_client(Services())
    sign_in(c, "alice", "user")
    assert c.post(f"{API}/measure/machines", json=MACHINE).status_code == 201
    assert c.post(f"{API}/measure/machines", json={**MACHINE, "kw": 11}).status_code == 200  # update
    s = {"machine_id": "MTR-C", "at": "2026-12-01T03:00:00Z", "duration_s": 90, "rms": 2.1, "cnn": PRED, "xgb": None}
    assert c.post(f"{API}/measure/sessions", json=s).status_code == 201
    h = c.get(f"{API}/measure/history").json()
    assert h[0]["machine"]["kw"] == 11 and h[0]["machine"]["supply_hz"] == 30
    assert h[0]["sessions"][0]["by"] == "alice" and h[0]["sessions"][0]["cnn"]["label"] == "Normal"
    assert c.post(f"{API}/measure/sessions", json={**s, "machine_id": "NOPE"}).status_code == 404
    assert c.post(f"{API}/measure/sessions", json={**s, "at": "not a date"}).status_code == 422
    assert c.post(f"{API}/measure/sessions", json={**s, "extra": 1}).status_code == 422
    assert c.post(f"{API}/measure/machines", json={**MACHINE, "id": "../x"}).status_code == 422
    assert c.post(f"{API}/measure/machines", json={**MACHINE, "kw": 0}).status_code == 422


def test_delete_one_day_of_measurements(make_client):
    c = make_client(Services())
    sign_in(c, "boss")
    assert c.post(f"{API}/measure/machines", json=MACHINE).status_code == 201
    base = {"machine_id": "MTR-C", "duration_s": 60, "rms": 2.0, "cnn": None, "xgb": None}
    # Bangkok day 2026-12-08 = 2026-12-07T17:00Z .. 2026-12-08T17:00Z
    for at in ["2026-12-07T16:59:59Z", "2026-12-07T17:00:00.000Z", "2026-12-08T09:30:00Z", "2026-12-08T17:00:00Z"]:
        assert c.post(f"{API}/measure/sessions", json={**base, "at": at}).status_code == 201
    r = c.delete(f"{API}/measure/machines/MTR-C/sessions", params={"date": "2026-12-08"})
    assert r.status_code == 200 and r.json() == {"deleted": 2, "kept": 0}
    left = [s["at"] for s in c.get(f"{API}/measure/history").json()[0]["sessions"]]
    assert left == ["2026-12-07T16:59:59Z", "2026-12-08T17:00:00Z"]  # the days before and after are kept
    assert c.delete(f"{API}/measure/machines/MTR-C/sessions", params={"date": "2026-12-08"}).json() == {
        "deleted": 0,
        "kept": 0,
    }
    assert c.delete(f"{API}/measure/machines/NOPE/sessions", params={"date": "2026-12-08"}).status_code == 404
    assert c.delete(f"{API}/measure/machines/MTR-C/sessions", params={"date": "2026-13-40"}).status_code == 422
    assert c.delete(f"{API}/measure/machines/MTR-C/sessions").status_code == 422
    with c.app.state.ctx.db.read() as conn:
        row = conn.execute("SELECT action, target, detail FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    assert row["action"] == "measure.sessions_delete_day" and row["detail"] == "date=2026-12-08 deleted=0 kept=0"


def test_a_user_deletes_only_their_own_measurements_of_a_day(make_client):
    c = make_client(Services())
    base = {"machine_id": "MTR-C", "duration_s": 60, "rms": 2.0, "cnn": None, "xgb": None}
    sign_in(c, "alice", "user")
    assert c.post(f"{API}/measure/machines", json=MACHINE).status_code == 201
    assert c.post(f"{API}/measure/sessions", json={**base, "at": "2026-12-08T02:00:00Z"}).status_code == 201
    c.post(f"{API}/auth/logout")
    sign_in(c, "bobby", "user")
    assert c.post(f"{API}/measure/sessions", json={**base, "at": "2026-12-08T03:00:00Z"}).status_code == 201
    assert c.post(f"{API}/measure/sessions", json={**base, "at": "2026-12-08T04:00:00Z"}).status_code == 201
    r = c.delete(f"{API}/measure/machines/MTR-C/sessions", params={"date": "2026-12-08"})
    assert r.status_code == 200 and r.json() == {"deleted": 2, "kept": 1}  # alice's measurement stays
    left = c.get(f"{API}/measure/history").json()[0]["sessions"]
    assert [s["by"] for s in left] == ["alice"]
    with c.app.state.ctx.db.read() as conn:
        detail = conn.execute("SELECT detail FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()["detail"]
    assert detail == "date=2026-12-08 deleted=2 kept=1 own_only"
    # a super admin removes the rest of the day, whoever saved it
    c.post(f"{API}/auth/logout")
    sign_in(c, "boss")
    assert c.delete(f"{API}/measure/machines/MTR-C/sessions", params={"date": "2026-12-08"}).json() == {
        "deleted": 1,
        "kept": 0,
    }


# ---------------- live: pure frame computation ----------------


def vib_raw(n: int, fs: float = 1000.0, f: float = 25.0, a_ms2: float = 0.5, noise: float = 0.0):
    t = np.arange(n) / fs
    raw = np.zeros((n, 3))
    raw[:, 0] = a_ms2 * np.sin(2 * np.pi * f * t) + noise * np.random.default_rng(1).standard_normal(n)
    raw[:, 2] = G
    return t, raw


def test_compute_frame_measures_velocity_and_peaks():
    t, raw = vib_raw(6000)
    setup = {"rpm": 1500.0, "supply_hz": None}  # 1500 rpm = 25 Hz: the 1x peak
    f = compute_frame(t, raw, np.eye(3), np.array([0, 0, G]), None, setup, None, deque(maxlen=20), 6.0, 0.0)
    assert f is not None
    expected_rms = 0.5 / (2 * math.pi * 25) * 1000 / math.sqrt(2)  # mm/s
    assert f["rms"]["x"] == pytest.approx(expected_rms, rel=0.1)
    assert f["rms"]["y"] < 0.05 * f["rms"]["x"]
    assert f["level"] == f["rms"]["x"] and f["min20"] == f["max20"] == f["mean20"] == f["level"]
    assert len(f["waveform"]["t"]) == 300 and len(f["spectrum"]["hz"]) == 401
    peak = f["peaks"][0]
    assert peak["label"].startswith("1×") and peak["hz"] == pytest.approx(25.0)
    assert peak["x"] == pytest.approx(expected_rms * math.sqrt(2), rel=0.15)
    assert f["cnn"] is None and f["xgb"] is None  # no predictor
    assert f["clipping"] is False


def test_compute_frame_too_short_and_clipping():
    t, raw = vib_raw(2000)
    assert compute_frame(t, raw, np.eye(3), np.array([0, 0, G]), None, {}, None, deque(maxlen=20), 2.0, 0.0) is None
    t, raw = vib_raw(6000)
    raw[100, 1] = 2 * G  # at the +/-2 g stop
    f = compute_frame(t, raw, np.eye(3), np.array([0, 0, G]), None, {}, None, deque(maxlen=20), 6.0, 1.5)
    assert f is not None and f["clipping"] is True and f["readErrorPct"] == 1.5 and f["peaks"] == []


# ---------------- live: thread on a virtual clock ----------------


class FakeBus:
    """Samples at 1 kHz of a 25 Hz vibration plus gravity; sample k is at t = k / 1000 s whatever the real time."""

    def __init__(self) -> None:
        self.k = 0
        self.closed = False

    def read_i2c_block_data(self, addr: int, reg: int, n: int) -> list[int]:
        t = self.k / 1000.0
        self.k += 1
        ax = int(0.5 / G * 16384 * math.sin(2 * math.pi * 25 * t))
        vals = [ax, 0, 16384]
        if n == 14:  # accel, temperature, gyro: 10 deg/s at 25 Hz about Z
            vals += [0, 0, 0, int(10 * 131 * math.sin(2 * math.pi * 25 * t))]
        out: list[int] = []
        for v in vals:
            v &= 0xFFFF
            out += [v >> 8, v & 0xFF]
        return out

    def write_byte_data(self, *a) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class VirtualClock:
    def __init__(self) -> None:
        self.t = 0.0

    def perf(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


class FakePredictor:
    classes = ["normal", "abnormal"]

    def predict(self, vel):
        assert vel.shape[1] == 3 and len(vel) >= 512
        return {"cnn": to_ui(np.array([0.8, 0.2]), self.classes), "xgb": to_ui(np.array([0.7, 0.3]), self.classes)}


def wait_for(fn, timeout=30.0):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.02)
    raise AssertionError("timeout")


def test_live_session_produces_frames_and_releases_the_sensor():
    clock, bus = VirtualClock(), FakeBus()
    live = LiveMeasurer(
        predictor=FakePredictor(),
        bus_factory=lambda: bus,
        calibrate_s=0.3,
        window_s=5.6,
        idle_timeout_s=1e9,
        perf=clock.perf,
        sleep=clock.sleep,
    )
    live.start({"rpm": 1500.0, "supply_hz": None})
    fr = wait_for(lambda: live.frame()["frame"])
    assert live.frame()["state"] == "running"
    assert fr["level"] == pytest.approx(0.5 / (2 * math.pi * 25) * 1000 / math.sqrt(2), rel=0.1)
    assert fr["cnn"]["label"] == "Normal" and fr["xgb"]["probs"]["Others"] == pytest.approx(0.3)
    live.stop()
    assert live.frame()["state"] == "idle" and bus.closed and not live.running()


def test_compute_frame_reports_displacement_and_motion():
    t, raw = vib_raw(6000)
    gyro = np.zeros((6000, 3))
    gyro[:, 2] = 10.0 * np.sin(2 * np.pi * 25 * t)  # deg/s about Z
    f = compute_frame(t, raw, np.eye(3), np.array([0, 0, G]), None, {}, None, deque(maxlen=20), 6.0, 0.0, gyro=gyro)
    assert f is not None
    disp_amp_um = 0.5 / (2 * math.pi * 25) ** 2 * 1e6
    assert f["displacement"]["x"] == pytest.approx(2 * disp_amp_um, rel=0.05)
    assert f["displacement"]["y"] < 0.05 * f["displacement"]["x"]
    m = f["motion"]
    lin = m["linear"]["x"]
    assert lin["pp"] == pytest.approx(f["displacement"]["x"]) and lin["pos"] == pytest.approx(disp_amp_um, rel=0.05)
    assert lin["neg"] == pytest.approx(disp_amp_um, rel=0.05) and lin["rms"] == pytest.approx(f["rms"]["x"])
    ang = m["angular"]["z"]
    assert ang["pp"] == pytest.approx(2 * 10 / (2 * math.pi * 25), rel=0.05)  # deg
    assert ang["rms"] == pytest.approx(10 / math.sqrt(2), rel=0.05)  # deg/s
    assert m["angular"]["x"]["pp"] < 1e-6 and m["gyroClipping"] is False
    assert m["rateHz"] == pytest.approx(1000.0, rel=0.01)
    plain = compute_frame(t, raw, np.eye(3), np.array([0, 0, G]), None, {}, None, deque(maxlen=20), 6.0, 0.0)
    assert plain is not None and plain["motion"] is None


def test_live_setup_changes_without_restarting_and_gyro_mode():
    clock, bus = VirtualClock(), FakeBus()
    live = LiveMeasurer(
        bus_factory=lambda: bus, calibrate_s=0.3, window_s=5.6, idle_timeout_s=1e9, perf=clock.perf, sleep=clock.sleep
    )
    assert live.update_setup({"rpm": 1500.0}) is False  # nothing running
    live.start({"rpm": None, "supply_hz": None}, gyro=True)
    fr = wait_for(lambda: live.frame()["frame"])
    assert fr["peaks"] == [] and fr["motion"]["angular"]["z"]["pp"] > 0
    thread = live._thread
    assert live.update_setup({"rpm": 1500.0, "supply_hz": 50.0}) is True
    fr2 = wait_for(lambda: (f := live.frame()["frame"]) and f["peaks"] and f)
    assert [p["hz"] for p in fr2["peaks"]] == pytest.approx([25.0, 50.0, 100.0])
    assert live._thread is thread and fr2["elapsedSec"] > fr["elapsedSec"]  # same session, not re-levelled
    assert live.setup() == {"rpm": 1500.0, "supply_hz": 50.0, "gyro": True}
    live.stop()


def test_live_setup_and_gyro_endpoints(make_client):
    c = make_client(Services())
    sign_in(c, "operator", "user")
    r = c.post(f"{API}/measure/live/setup", json={"rpm": 1450, "supply_hz": 50})
    assert r.status_code == 409 and r.json()["code"] == "not_running"
    assert c.post(f"{API}/measure/live/setup", json={"rpm": -1}).status_code == 422
    r = c.post(f"{API}/measure/live/start", json={"gyro": True})
    assert r.status_code == 403  # 6-axis motion is super_admin only
    live = c.app.state.ctx.services.live_measure
    live.running = lambda: True  # pretend a session runs; update_setup only stores the values
    r = c.post(f"{API}/measure/live/setup", json={"rpm": 1450, "supply_hz": 50})
    assert r.status_code == 200 and r.json() == {"rpm": 1450, "supply_hz": 50}
    assert live.setup()["rpm"] == 1450


def test_live_reports_sensor_errors_as_codes():
    def broken():
        raise OSError("no bus")

    live = LiveMeasurer(bus_factory=broken)
    # open_sensor maps OSError to RecorderError; a raw factory error is reported as internal, never as a traceback
    live.start({})
    st = wait_for(lambda: live.frame() if live.frame()["state"] == "error" else None)
    assert st["message"] == "internal" and "no bus" not in str(st)


def test_live_and_recording_exclude_each_other(make_client):
    c = make_client(Services())
    sign_in(c, "boss")
    ctx = c.app.state.ctx
    # recording running -> live refuses
    ctx.services.live_measure.collect_busy = lambda: True
    r = c.post(f"{API}/measure/live/start", json={"rpm": 1450})
    assert r.status_code == 409 and r.json()["code"] == "sensor_busy"
    with pytest.raises(LiveBusy):
        ctx.services.live_measure.start({})
    # idle: frame endpoint answers with the state and whether a model is loaded
    ctx.services.live_measure.collect_busy = lambda: False
    j = c.get(f"{API}/measure/live/frame").json()
    assert j["state"] == "idle" and j["frame"] is None and j["model_loaded"] is False
    assert c.post(f"{API}/measure/live/stop").status_code == 204


def test_collect_start_stops_live_first(make_client, tmp_path):
    from app.collect.manager import CollectManager

    stopped: list[bool] = []
    mgr = CollectManager(str(tmp_path / "c"), command=lambda a: ["python", "-c", "pass"])
    mgr.before_start = lambda: stopped.append(True)
    mgr.start("normal", 5, "a", None)
    assert stopped == [True]


def test_probe_sensor_caches_and_does_not_touch_the_bus_while_busy():
    calls: list[int] = []
    busy = [False]
    now = [0.0]
    p = ProbeSensor(busy=lambda: busy[0], read=lambda: calls.append(1) or True, ttl_s=5, monotonic=lambda: now[0])
    assert p.sensor_ok() and p.sensor_ok() and len(calls) == 1
    now[0] = 6
    p.sensor_ok()
    assert len(calls) == 2
    busy[0] = True
    now[0] = 100
    assert p.sensor_ok() and len(calls) == 2


# ---------------- models ----------------


def test_class_mapping_to_dashboard_names():
    assert ui_name("normal") == "Normal" and ui_name("Unbalance_50g") == "Unbalance"
    assert ui_name("looseness") == "Foundation looseness" and ui_name("abnormal") == "Others"
    ui = to_ui(np.array([0.1, 0.6, 0.3]), ["normal", "wear", "abnormal"])
    assert ui["label"] == "Others" and ui["confidence"] == pytest.approx(0.9)
    assert sum(ui["probs"].values()) == pytest.approx(1.0)


def test_predictor_load_is_none_when_models_are_missing(tmp_path):
    assert Predictor.load(str(tmp_path)) is None
    assert Predictor.load(str(tmp_path / "nope")) is None


@pytest.mark.skipif(
    not (REPO / "ml" / "models" / "meta.json").exists() or pytest.importorskip("onnxruntime") is None,
    reason="models or onnxruntime not available",
)
def test_real_models_predict_a_four_class_shaped_result():
    pred = Predictor.load(str(REPO / "ml" / "models"))
    assert pred is not None and pred.classes == ["normal", "abnormal"]
    rng = np.random.default_rng(0)
    out = pred.predict(rng.standard_normal((768, 3)))
    assert out is not None
    for k in ("cnn", "xgb"):
        assert out[k]["label"] in ("Normal", "Others")
        assert sum(out[k]["probs"].values()) == pytest.approx(1.0, abs=1e-3)
    assert pred.predict(np.zeros((100, 3))) is None


# ---------------- Wi-Fi / hotspot ----------------


def test_nmcli_escape_parsing():
    assert _split_nmcli(r"My\:Wifi:80:WPA2") == ["My:Wifi", "80", "WPA2"]
    assert _split_nmcli("a:b:") == ["a", "b", ""]


def test_unix_socket_wifi_parses_host_replies():
    class W(UnixSocketWifi):
        def _request(self, line, timeout=None):
            cmd = line.split("\t")[0]
            return {
                "SCAN": ["Plant:60:WPA2", "Plant:80:WPA2", ":90:", "Open:40:--", r"Cafe\:5G:70:WPA2"],
                "SAVED": ["Plant:yes:1764000000", "Old:no:0"],
                "INFO": [
                    "HOSTNAME:vimpac",
                    "IP:192.168.1.7",
                    "SIGNAL:71",
                    "HOTSPOT_SSID:VIMPAC",
                    "HOTSPOT_ON:no",
                    "HOTSPOT_IP:10.42.0.1",
                ],
            }.get(cmd, [])

    w = W("/x")
    scan = w.scan()
    assert (
        [s["ssid"] for s in scan] == ["Plant", "Cafe:5G", "Open"]
        and scan[0]["signal"] == 80
        and scan[2]["secured"] is False
    )
    assert w.saved() == [
        {"ssid": "Plant", "active": True, "last_used": 1764000000},
        {"ssid": "Old", "active": False, "last_used": None},
    ]
    info = w.info()
    assert info["ip"] == "192.168.1.7" and info["signal"] == 71 and info["hotspot_on"] is False
    with pytest.raises(ValueError):
        w.connect("bad\tssid", "password123")
    with pytest.raises(ValueError):
        w.activate("line\nbreak")


class FakeWifi:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def status(self):
        return WifiStatus(True, "Plant")

    def info(self):
        return {
            "hostname": "vimpac",
            "ip": "192.168.1.7",
            "signal": 71,
            "hotspot_ssid": "VIMPAC",
            "hotspot_on": False,
            "hotspot_ip": "10.42.0.1",
        }

    def saved(self):
        return [{"ssid": "Plant", "active": True, "last_used": None}]

    def scan(self):
        return [{"ssid": "Plant", "signal": 80, "secured": True}]

    def connect(self, ssid, password):
        self.calls.append(("connect", ssid, password))

    def activate(self, ssid):
        self.calls.append(("activate", ssid))

    def hotspot(self, on):
        self.calls.append(("hotspot", on))


def test_network_overview_saved_switch_and_hotspot(make_client):
    wifi = FakeWifi()
    c = make_client(Services(wifi=wifi))
    sign_in(c, "boss")
    ov = c.get(f"{API}/network/overview").json()
    assert ov["ssid"] == "Plant" and ov["ip"] == "192.168.1.7" and ov["hostname"] == "vimpac"
    assert ov["hotspot"] == {"ssid": "VIMPAC", "on": False, "ip": "10.42.0.1"} and ov["saved"][0]["ssid"] == "Plant"
    assert c.post(f"{API}/network/wifi/saved/connect", json={"ssid": "Plant"}).status_code == 202
    assert c.post(f"{API}/network/hotspot", json={"on": True}).status_code == 202
    assert c.post(f"{API}/network/hotspot", json={"on": "yes please", "x": 1}).status_code == 422
    assert wifi.calls == [("activate", "Plant"), ("hotspot", True)]
    with c.app.state.ctx.db.read() as conn:
        acts = [r[0] for r in conn.execute("SELECT action FROM audit_log")]
    assert "network.wifi_switch" in acts and "network.hotspot" in acts


def test_network_overview_hides_saved_networks_from_plain_users(make_client):
    c = make_client(Services(wifi=FakeWifi()))
    sign_in(c, "worker", "user")
    ov = c.get(f"{API}/network/overview").json()
    assert ov["ssid"] == "Plant" and ov["saved"] == []


def test_network_overview_survives_a_dead_host_service(make_client):
    class Dead(FakeWifi):
        def status(self):
            raise WifiUnavailable()

    c = make_client(Services(wifi=Dead()))
    sign_in(c, "boss")
    ov = c.get(f"{API}/network/overview").json()
    assert ov["connected"] is False and ov["saved"] == []
    assert c.post(f"{API}/network/hotspot", json={"on": False}).status_code == 202


def test_open_network_connect_without_password(make_client):
    wifi = FakeWifi()
    c = make_client(Services(wifi=wifi))
    sign_in(c, "boss")
    assert c.post(f"{API}/network/wifi/connect", json={"ssid": "Cafe"}).status_code == 202
    assert wifi.calls == [("connect", "Cafe", "")]
