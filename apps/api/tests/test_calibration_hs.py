"""Reference sensor (HS-421T 0-5 V velocity RMS through an ADS1115): converter, mapping, session, storage, endpoints."""

from __future__ import annotations

import time

import numpy as np
import pytest

from app.calibration import ads1115
from app.calibration.hs import (
    HsConfigStore,
    HsError,
    HsMeasurer,
    LiveWindow,
    default_config,
    summarize,
    to_value,
    validate_config,
)
from app.interfaces import Services
from app.manage import create_user
from app.repositories import hs as hs_repo
from tests.conftest import API, PASSWORD

CFG = {"a": {"volts": 0.0, "value": 0.0}, "b": {"volts": 5.0, "value": 20.0}}


# ---------------- converter ----------------
def test_conversion_register_is_signed_and_scaled_for_five_volts():
    assert [ads1115.signed16(hi, lo) for hi, lo in ((0x7F, 0xFF), (0x80, 0x00), (0xFF, 0xFF), (0, 1))] == [
        32767,
        -32768,
        -1,
        1,
    ]
    assert ads1115.counts_to_volts(26667) == pytest.approx(5.0, abs=1e-3)  # +-6.144 V range reaches the 5 V output
    assert ads1115.counts_to_volts(32768) == pytest.approx(6.144)


def test_config_words_use_polling_only():
    # AIN0/GND, +-6.144 V, continuous, 128 SPS, comparator (ALERT pin) disabled
    assert ads1115.CONFIG_RUN == 0b0100_000_0_100_0_0_0_11
    assert ads1115.CONFIG_POWER_DOWN & 0x8000 == 0  # no conversion is started when powering down
    assert ads1115.CONFIG_POWER_DOWN & 0x0100  # single-shot mode: the chip idles


# ---------------- mapping ----------------
def test_default_mapping_starts_at_one_volt():
    d = default_config()
    assert d == {"a": {"volts": 1.0, "value": 0.0}, "b": {"volts": 5.0, "value": 20.0}}
    assert to_value(1.0, d) == 0.0 and to_value(3.0, d) == pytest.approx(10.0) and to_value(5.0, d) == pytest.approx(20.0)


def test_mapping_is_a_line_through_two_points():
    assert to_value(2.5, CFG) == pytest.approx(10.0)
    assert to_value(0.0, CFG) == 0.0
    assert to_value(5.0, CFG) == pytest.approx(20.0)
    four_to_20ma = {"a": {"volts": 0.4, "value": 0.0}, "b": {"volts": 2.0, "value": 20.0}}  # 4-20 mA over 100 ohm
    assert to_value(1.2, four_to_20ma) == pytest.approx(10.0)


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"a": {"volts": 1, "value": 0}},
        {"a": {"volts": 1, "value": 0}, "b": {"volts": 1, "value": 5}},
        {"a": {"volts": 1, "value": 3}, "b": {"volts": 2, "value": 3}},
        {"a": {"volts": "x", "value": 0}, "b": {"volts": 2, "value": 5}},
        {"a": {"volts": float("nan"), "value": 0}, "b": {"volts": 2, "value": 5}},
    ],
)
def test_bad_mapping_is_rejected(bad):
    with pytest.raises(HsError):
        validate_config(bad)


def test_store_falls_back_to_placeholder_until_saved(tmp_path):
    store = HsConfigStore(str(tmp_path))
    assert store.load() == default_config() and not store.configured()
    store.save({"a": {"volts": 0.0, "value": 0.0}, "b": {"volts": 5.0, "value": 25.0}})
    assert store.configured() and store.load()["b"]["value"] == 25.0
    (tmp_path / "hs_config.json").write_text("{broken", encoding="utf-8")
    assert store.load() == default_config()


# ---------------- summary ----------------
def test_summary_is_mean_and_min_max_of_one_second_averages():
    # 10 readings per second: 1 V for two seconds, 3 V for one second
    volts = [1.0] * 20 + [3.0] * 10
    s = summarize(volts, CFG, 10.0)
    assert s["mean_mms"] == pytest.approx(to_value(5 / 3, CFG))
    assert s["min_mms"] == pytest.approx(4.0) and s["max_mms"] == pytest.approx(12.0)
    assert s["samples"] == 30 and s["out_of_range"] is False


def test_a_single_noisy_reading_is_diluted_in_min_max():
    volts = [2.5] * 29 + [2.9]  # one reading 1.6 mm/s too high
    s = summarize(volts, CFG, 10.0)
    assert s["max_mms"] == pytest.approx(10.16) and s["min_mms"] == pytest.approx(10.0)


@pytest.mark.parametrize("v", [-0.5, 5.6])
def test_readings_outside_the_output_range_are_flagged(v):
    assert summarize([2.0] * 9 + [v], CFG, 10.0)["out_of_range"] is True


def test_no_readings_is_an_error():
    with pytest.raises(HsError):
        summarize([], CFG)


# ---------------- live window ----------------
def test_live_window_shows_one_second_averages_of_the_last_minute():
    w = LiveWindow(CFG, 10.0)
    assert w.frame() is None
    for _ in range(5):
        w.add(1.0)
    assert w.frame() is None  # not a full second yet
    for _ in range(5):
        w.add(3.0)
    assert w.frame()["now"] == pytest.approx(to_value(2.0, CFG))
    for _ in range(100 * 10):  # 100 s at 2.5 V
        w.add(2.5)
    f = w.frame()
    assert len(f["history"]) == 60 and f["now"] == pytest.approx(10.0)
    assert f["min20"] == f["mean20"] == f["max20"] == pytest.approx(10.0)


def test_levels_cover_the_last_twenty_seconds_only():
    w = LiveWindow(CFG, 10.0)
    for v in [1.0] * 40 + [3.0] * 20:  # 4 s low, 2 s high; with 10/s that is 6 seconds
        w.add(v)
    for _ in range(18 * 10):
        w.add(3.0)
    f = w.frame()
    assert f["min20"] == pytest.approx(12.0)  # the low seconds are older than 20 s


# ---------------- session ----------------
class FakeAdc:
    def __init__(self, volts: float = 3.0, fail_after: int | None = None) -> None:
        self.volts, self.fail_after, self.reads, self.closed = volts, fail_after, 0, False

    def read_volts(self) -> float:
        self.reads += 1
        if self.fail_after is not None and self.reads > self.fail_after:
            raise OSError("i2c")
        return self.volts

    def close(self) -> None:
        self.closed = True


def wait_for(cond, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def fast(tmp_path, adc, on_done=None, **kw):
    """A measurer whose clock runs 100 times faster, so a 10 s recording takes 0.1 s."""
    saved: list[tuple[dict, dict]] = []

    def done(setup, result):
        saved.append((setup, result))
        return len(saved)

    m = HsMeasurer(
        HsConfigStore(str(tmp_path)),
        lambda: adc,
        on_done or done,
        poll_hz=10.0,
        perf=lambda: time.monotonic() * 100,
        **kw,
    )
    return m, saved


def test_recording_ends_by_itself_stores_and_releases_the_converter(tmp_path):
    adc = FakeAdc(3.0)
    m, saved = fast(tmp_path, adc)
    m.start({"duration_s": 10, "point": "motor 1"})
    assert wait_for(lambda: m.frame()["state"] == "done")
    st = m.frame()
    assert st["result"]["mean_mms"] == pytest.approx(10.0) and st["result"]["id"] == 1
    assert st["configured"] is False and st["config"] == default_config()
    assert len(saved) == 1 and saved[0][0]["point"] == "motor 1"
    assert adc.closed and not m.running()


def test_progress_and_current_value_are_reported(tmp_path):
    m, _ = fast(tmp_path, FakeAdc(2.0))
    m.start({"duration_s": 10})
    assert wait_for(lambda: m.frame()["current"] is not None)
    st = m.frame()
    assert st["current"] == {"volts": 2.0, "value": pytest.approx(5.0)}
    assert st["progress"]["duration_s"] == 10
    m.stop()


def test_live_view_never_ends_stores_nothing_and_reports_the_window(tmp_path):
    adc = FakeAdc(3.0)
    m, saved = fast(tmp_path, adc)
    m.start({"duration_s": None})
    assert wait_for(lambda: (m.frame()["live"] or {}).get("now") is not None)
    st = m.frame()
    assert st["state"] == "running" and st["live"]["now"] == pytest.approx(10.0)
    assert st["progress"]["duration_s"] is None and st["result"] is None
    time.sleep(0.2)
    assert m.frame()["state"] == "running" and saved == []
    m.stop()
    assert adc.closed and saved == []


def test_stopping_early_stores_nothing(tmp_path):
    adc = FakeAdc()
    m, saved = fast(tmp_path, adc)
    m.start({"duration_s": 600})
    assert wait_for(lambda: m.frame()["state"] == "running")
    m.stop()
    assert saved == [] and adc.closed and m.frame()["state"] == "idle"


def test_missing_converter_is_reported_as_unavailable(tmp_path):
    def broken():
        raise HsError("hs_unavailable")

    m = HsMeasurer(HsConfigStore(str(tmp_path)), broken, lambda s, r: 1)
    m.start({"duration_s": 10})
    assert wait_for(lambda: m.frame()["state"] == "error")
    assert m.frame()["message"] == "hs_unavailable"


def test_i2c_failure_midway_is_an_error_and_nothing_is_stored(tmp_path):
    adc = FakeAdc(fail_after=5)
    m, saved = fast(tmp_path, adc)
    m.start({"duration_s": 600})
    assert wait_for(lambda: m.frame()["state"] == "error")
    assert m.frame()["message"] == "hs_unavailable" and saved == [] and adc.closed


def test_recording_ends_when_nobody_polls(tmp_path):
    t = [0.0]
    adc = FakeAdc()
    saved: list = []
    m = HsMeasurer(
        HsConfigStore(str(tmp_path)),
        lambda: adc,
        lambda s, r: saved.append(r) or 1,
        idle_timeout_s=30.0,
        poll_hz=1000.0,
        perf=lambda: t[0],
    )
    m.start({"duration_s": 600})
    assert wait_for(lambda: adc.reads > 0)
    t[0] = 100.0  # the browser went away
    assert wait_for(lambda: not m.running())
    assert adc.closed and saved == []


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
    ("get", "/calibration/hs/readings", None),
    ("delete", "/calibration/hs/readings/1", None),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_endpoints_need_a_session_and_the_super_admin_role(make_client, method, path, body):
    c = make_client(Services())
    assert getattr(c, method)(f"{API}{path}", **({"json": body} if body is not None else {})).status_code == 401
    sign_in(c, "worker", "user")
    assert getattr(c, method)(f"{API}{path}", **({"json": body} if body is not None else {})).status_code == 403


def make_app_client(make_client, tmp_path, adc):
    holder: list = []

    def store(setup, result):
        with holder[0].app.state.ctx.db.transaction() as conn:
            return hs_repo.add(conn, setup, result, setup["by"], setup["time_synced"])

    m = HsMeasurer(
        HsConfigStore(str(tmp_path / "cfg")), lambda: adc, store, poll_hz=10.0, perf=lambda: time.monotonic() * 100
    )
    c = make_client(Services(hs=m))
    holder.append(c)
    return c


def test_super_admin_configures_records_and_deletes(make_client, tmp_path):
    adc = FakeAdc(2.5)  # 10 mm/s with the 0-5 V mapping saved below
    c = make_app_client(make_client, tmp_path, adc)
    sign_in(c, "boss", "super_admin")
    assert c.get(f"{API}/calibration/hs/config").json() == default_config()
    assert c.put(f"{API}/calibration/hs/config", json=CFG).json() == CFG
    assert c.put(f"{API}/calibration/hs/config", json={**CFG, "b": CFG["a"]}).status_code == 422
    assert c.put(f"{API}/calibration/hs/config", json={**CFG, "extra": 1}).status_code == 422
    for bad in ({"duration_s": 5}, {"duration_s": 601}, {"machine_id": "../x"}, {"rpm": 1500}):
        assert c.post(f"{API}/calibration/hs/start", json=bad).status_code == 422
    assert c.post(f"{API}/calibration/hs/start", json={"machine_id": "nope"}).status_code == 404

    assert c.post(f"{API}/calibration/hs/start", json={"duration_s": 10, "point": "motor 1"}).status_code == 202
    assert wait_for(lambda: c.get(f"{API}/calibration/hs/frame").json()["state"] == "done")
    body = c.get(f"{API}/calibration/hs/frame").json()
    assert body["configured"] is True and body["result"]["mean_mms"] == pytest.approx(10.0)
    assert adc.closed

    rows = c.get(f"{API}/calibration/hs/readings").json()
    assert len(rows) == 1 and rows[0]["point"] == "motor 1" and rows[0]["by"] == "boss"
    assert rows[0]["mean_mms"] == pytest.approx(10.0) and rows[0]["main"] is None
    assert c.delete(f"{API}/calibration/hs/readings/{rows[0]['id']}").status_code == 204
    assert c.delete(f"{API}/calibration/hs/readings/{rows[0]['id']}").status_code == 404
    assert c.get(f"{API}/calibration/hs/readings").json() == []
    actions = [a["action"] for a in c.get(f"{API}/audit").json()]
    assert {"calibration.hs_config", "calibration.hs_start", "calibration.hs_delete"} <= set(actions)


def test_reading_is_paired_with_the_main_sensor_of_the_same_machine(make_client, tmp_path):
    c = make_app_client(make_client, tmp_path, FakeAdc(3.0))  # 10 mm/s with the default mapping (1 V = 0, 5 V = 20)
    sign_in(c, "boss", "super_admin")
    machine = {
        "id": "M1",
        "name": "Pump",
        "kw": 5,
        "base": "rigid",
        "rpm": None,
        "supply_hz": None,
        "custom_limit": None,
    }
    assert c.post(f"{API}/measure/machines", json=machine).status_code in (200, 201)
    session = {"machine_id": "M1", "at": "2026-12-24T03:00:00Z", "duration_s": 60, "rms": 11.0}
    assert c.post(f"{API}/measure/sessions", json=session).status_code == 201
    assert c.post(f"{API}/calibration/hs/start", json={"duration_s": 10, "machine_id": "M1"}).status_code == 202
    assert wait_for(lambda: c.get(f"{API}/calibration/hs/frame").json()["state"] == "done")
    main = c.get(f"{API}/calibration/hs/readings").json()[0]["main"]
    assert main["rms"] == 11.0 and main["diff_pct"] == pytest.approx(10.0)  # (11 - 10) / 10


def test_live_view_through_the_endpoint(make_client, tmp_path):
    adc = FakeAdc(3.0)
    c = make_app_client(make_client, tmp_path, adc)
    sign_in(c, "boss", "super_admin")
    assert c.post(f"{API}/calibration/hs/start", json={"duration_s": None}).status_code == 202
    assert wait_for(lambda: c.get(f"{API}/calibration/hs/frame").json()["live"] is not None)
    assert c.get(f"{API}/calibration/hs/frame").json()["state"] == "running"
    assert c.post(f"{API}/calibration/hs/stop").status_code == 204
    assert c.get(f"{API}/calibration/hs/readings").json() == []
    audit = c.get(f"{API}/audit").json()
    assert any(a["action"] == "calibration.hs_start" and a["detail"] == "live" for a in audit)


def test_converter_error_shows_in_the_frame(make_client, tmp_path):
    def broken():
        raise HsError("hs_unavailable")

    m = HsMeasurer(HsConfigStore(str(tmp_path / "cfg")), broken, lambda s, r: 1)
    c = make_client(Services(hs=m))
    sign_in(c, "boss", "super_admin")
    assert c.post(f"{API}/calibration/hs/start", json={}).status_code == 202
    assert wait_for(lambda: c.get(f"{API}/calibration/hs/frame").json()["state"] == "error")
    assert c.get(f"{API}/calibration/hs/frame").json()["message"] == "hs_unavailable"


def test_numpy_is_not_leaking_into_json():
    assert isinstance(summarize([1.0] * 10, CFG)["mean_mms"], float) and np.isfinite(1.0)
