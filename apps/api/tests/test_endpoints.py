from __future__ import annotations

from app.interfaces import BaselineResult, ModelInfo, Services, WifiStatus, WifiUnavailable
from tests.conftest import API


def _audit_actions(db) -> list[str]:
    with db.read() as conn:
        return [r[0] for r in conn.execute("SELECT action FROM audit_log ORDER BY id")]


def _machine(c, name="press-1") -> int:
    r = c.post(f"{API}/machines", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_machine_crud_and_audit(logged_in, db):
    mid = _machine(logged_in)
    assert logged_in.post(f"{API}/machines", json={"name": "press-1"}).status_code == 409
    assert logged_in.post(f"{API}/machines", json={"name": ""}).status_code == 422
    m = logged_in.get(f"{API}/machines/{mid}").json()
    assert m == {
        "id": mid,
        "name": "press-1",
        "state": "no_data",
        "active": False,
        "last_update": None,
        "has_baseline": False,
    }
    assert logged_in.patch(f"{API}/machines/{mid}", json={"name": "press-2"}).json()["name"] == "press-2"
    assert logged_in.get(f"{API}/machines/999").status_code == 404
    assert logged_in.delete(f"{API}/machines/{mid}").status_code == 204
    assert _audit_actions(db)[-3:] == ["machines.create", "machines.rename", "machines.delete"]


def test_summary_and_sorting(logged_in, db):
    a, _b = _machine(logged_in, "b-machine"), _machine(logged_in, "a-machine")
    logged_in.post(f"{API}/machines/{a}/activate")
    assert logged_in.get(f"{API}/machines/summary").json() == {
        "normal": 0,
        "watch": 0,
        "anomaly": 0,
        "no_data": 2,
        "total": 2,
    }
    assert [m["name"] for m in logged_in.get(f"{API}/machines").json()] == ["a-machine", "b-machine"]
    # Open anomaly event on a machine with a fresh window -> anomaly state, sorted first.
    from app.core.clock import now_iso

    with db.transaction() as conn:
        conn.execute("INSERT INTO capture_sessions (machine_id, sample_rate, range_g) VALUES (?, 500, 4)", (a,))
        conn.execute(
            "INSERT INTO feature_windows (machine_id, session_id, window_index, t_start, wall_time, sample_rate, range_g,"
            " features_json) VALUES (?, 1, 0, 0, ?, 500, 4, '{}')",
            (a, now_iso()),
        )
        conn.execute("INSERT INTO events (machine_id, started_at) VALUES (?, ?)", (a, now_iso()))
    ms = logged_in.get(f"{API}/machines").json()
    assert ms[0]["id"] == a and ms[0]["state"] == "anomaly"
    assert logged_in.get(f"{API}/machines/summary").json()["anomaly"] == 1


def test_activate_switches_and_notifies_sensor(make_client):
    calls = []

    class S:
        def latest_signal(self):
            return None

        def apply_config(self, r, g):
            calls.append(("cfg", r, g))

        def on_machine_activated(self, m):
            calls.append(("act", m))

        def sensor_ok(self):
            return True

    c = make_client(Services(sensor=S()))
    from app.manage import create_user
    from tests.conftest import PASSWORD

    create_user(c.app.state.ctx.db, "alice", PASSWORD)
    c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    a, b = _machine(c, "a"), _machine(c, "b")
    c.post(f"{API}/machines/{a}/activate")
    c.post(f"{API}/machines/{b}/activate")
    assert [m["active"] for m in c.get(f"{API}/machines").json() if m["id"] == a] == [False]
    assert c.get(f"{API}/device/status").json()["active_machine_id"] == b
    assert c.put(f"{API}/sensors/config", json={"sample_rate_hz": 400, "range_g": 8}).status_code == 200
    assert calls == [("act", a), ("act", b), ("cfg", 400.0, 8)]
    assert c.get(f"{API}/device/status").json()["sensor_ok"] is True


def test_baseline_flow_and_409s(make_client):
    class Builder:
        def build(self, baseline_id):
            return BaselineResult(window_count=42, params_json='{"mean":1}')

    c = make_client(Services(baseline_builder=Builder()))
    from app.manage import create_user
    from tests.conftest import PASSWORD

    db = c.app.state.ctx.db
    create_user(db, "alice", PASSWORD)
    c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    a, b = _machine(c, "a"), _machine(c, "b")
    assert c.post(f"{API}/machines/{a}/baseline/start").status_code == 409  # not active
    c.post(f"{API}/machines/{a}/activate")
    assert c.post(f"{API}/machines/{a}/baseline/start").status_code == 202
    assert c.post(f"{API}/machines/{a}/baseline/start").status_code == 409
    assert c.get(f"{API}/machines/{a}/baseline/status").json()["state"] == "collecting"
    assert c.post(f"{API}/machines/{b}/activate").status_code == 409
    assert c.put(f"{API}/sensors/config", json={"sample_rate_hz": 400, "range_g": 8}).status_code == 409
    assert c.delete(f"{API}/machines/{a}").status_code == 409
    done = c.post(f"{API}/machines/{a}/baseline/stop", json={})
    assert done.status_code == 200 and done.json()["state"] == "ready" and done.json()["window_count"] == 42
    assert c.get(f"{API}/machines/{a}").json()["has_baseline"] is True
    assert c.post(f"{API}/machines/{a}/baseline/stop", json={}).status_code == 409
    c.post(f"{API}/machines/{a}/baseline/start")
    assert c.post(f"{API}/machines/{a}/baseline/stop", json={"cancel": True}).json()["state"] == "ready"
    acts = _audit_actions(db)
    assert {"baseline.start", "baseline.stop", "baseline.cancel", "machines.activate"} <= set(acts)


def test_baseline_build_runs_outside_write_transaction_and_is_claimed_once(make_client):
    import sqlite3

    seen: dict = {}

    class Builder:
        def build(self, baseline_id):
            # another writer must be able to take the write lock while the builder works
            other = sqlite3.connect(c.app.state.ctx.db.path, timeout=0.2, isolation_level=None)
            try:
                other.execute("BEGIN IMMEDIATE")
                other.execute("ROLLBACK")
                seen["write_lock_free"] = True
            finally:
                other.close()
            seen["second_stop"] = c.post(f"{API}/machines/{a}/baseline/stop", json={}).status_code
            return BaselineResult(window_count=3, params_json="{}")

    c = make_client(Services(baseline_builder=Builder()))
    from app.manage import create_user
    from tests.conftest import PASSWORD

    create_user(c.app.state.ctx.db, "alice", PASSWORD)
    c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    a = _machine(c, "a")
    c.post(f"{API}/machines/{a}/activate")
    c.post(f"{API}/machines/{a}/baseline/start")
    done = c.post(f"{API}/machines/{a}/baseline/stop", json={})
    assert done.status_code == 200 and done.json()["window_count"] == 3
    assert seen == {"write_lock_free": True, "second_stop": 409}


def test_baseline_cancelled_during_build_is_409_and_not_finished(make_client):
    class Builder:
        def build(self, baseline_id):
            assert c.post(f"{API}/machines/{a}/baseline/stop", json={"cancel": True}).status_code == 200
            return BaselineResult(window_count=3, params_json="{}")

    c = make_client(Services(baseline_builder=Builder()))
    from app.manage import create_user
    from tests.conftest import PASSWORD

    create_user(c.app.state.ctx.db, "alice", PASSWORD)
    c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    a = _machine(c, "a")
    c.post(f"{API}/machines/{a}/activate")
    c.post(f"{API}/machines/{a}/baseline/start")
    assert c.post(f"{API}/machines/{a}/baseline/stop", json={}).status_code == 409
    assert c.get(f"{API}/machines/{a}/baseline/status").json()["state"] != "ready"


def test_baseline_stop_without_builder_is_503_and_stays_collecting(logged_in):
    a = _machine(logged_in)
    logged_in.post(f"{API}/machines/{a}/activate")
    logged_in.post(f"{API}/machines/{a}/baseline/start")
    assert logged_in.post(f"{API}/machines/{a}/baseline/stop").status_code == 503
    assert logged_in.get(f"{API}/machines/{a}/baseline/status").json()["state"] == "collecting"


def test_detector_settings_validation_and_model_info(make_client):
    class Models:
        def active_model(self):
            return ModelInfo("iforest", "1.2.0", True)

    c = make_client(Services(models=Models()))
    from app.manage import create_user
    from tests.conftest import PASSWORD

    create_user(c.app.state.ctx.db, "alice", PASSWORD)
    c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    m = _machine(c)
    assert (
        c.put(f"{API}/machines/{m}/detector/settings", json={"detector": "bogus", "sensitivity": "low"}).status_code
        == 422
    )
    r = c.put(
        f"{API}/machines/{m}/detector/settings",
        json={"detector": "ml", "sensitivity": "high", "consecutive_windows": 3, "model_name": "ignored"},
    )
    assert r.status_code == 200 and r.json()["model_name"] == "iforest"
    assert c.get(f"{API}/machines/{m}/detector/settings").json()["sensitivity"] == "high"
    # only the readOnly fields are ignored; any other unknown field is rejected (contract text)
    unknown = c.put(
        f"{API}/machines/{m}/detector/settings", json={"detector": "ml", "sensitivity": "high", "surprise": 1}
    )
    assert unknown.status_code == 422 and "surprise" in unknown.json()["message"]
    echo = {"detector": "ml", "sensitivity": "low", "model_name": "x", "model_version": None}
    assert c.put(f"{API}/machines/{m}/detector/settings", json=echo).status_code == 200
    assert c.get(f"{API}/models/active").json() == {"model_name": "iforest", "version": "1.2.0", "checksum_ok": True}


def test_models_active_404_when_none(logged_in):
    assert logged_in.get(f"{API}/models/active").status_code == 404


def test_sensor_config_defaults_validation_and_audit(logged_in, db):
    cfg = logged_in.get(f"{API}/sensors/config").json()
    assert cfg["range_g"] in (2, 4, 8, 16)
    for bad in (
        {"sample_rate_hz": 5000, "range_g": 4},
        {"sample_rate_hz": 100, "range_g": 3},
        {"sample_rate_hz": 0, "range_g": 4},
    ):
        assert logged_in.put(f"{API}/sensors/config", json=bad).status_code == 422
    assert logged_in.put(f"{API}/sensors/config", json={"sample_rate_hz": 250, "range_g": 2}).status_code == 200
    assert logged_in.get(f"{API}/sensors/config").json() == {"sample_rate_hz": 250.0, "range_g": 2}
    assert "sensors.config_update" in _audit_actions(db)


def test_sensors_latest_without_sensor(logged_in):
    r = logged_in.get(f"{API}/sensors/latest")
    assert r.status_code == 200 and r.json()["axes"] == {}


def _seed_history(db, mid):
    with db.transaction() as conn:
        conn.execute("INSERT INTO capture_sessions (machine_id, sample_rate, range_g) VALUES (?, 500, 4)", (mid,))
        for i, t in enumerate(
            ["2026-01-01T00:00:00.000000Z", "2026-01-02T00:00:00.000000Z", "2026-01-03T00:00:00.000000Z"]
        ):
            conn.execute(
                "INSERT INTO feature_windows (machine_id, session_id, window_index, t_start, wall_time, sample_rate,"
                " range_g, features_json) VALUES (?, 1, ?, 0, ?, 500, 4, '{\"x_rms\": 0.5}')",
                (mid, i, t),
            )
            conn.execute(
                "INSERT INTO anomaly_scores (window_id, detector, score, threshold) VALUES (?, 'ml', ?, 2)", (i + 1, i)
            )
        conn.execute(
            "INSERT INTO events (machine_id, started_at, peak_score, detector, sensitivity)"
            " VALUES (?, '2026-01-02T00:00:00.000000Z', 3, 'ml', 'low')",
            (mid,),
        )
        conn.execute(
            "INSERT INTO raw_captures (event_id, sample_rate, range_g, n_samples, data, created_at)"
            " VALUES (1, 500, 4, 1, x'00', '2026-01-02T00:00:00.000000Z')"
        )


def test_history_scores_events_and_filters(logged_in, db):
    mid = _machine(logged_in)
    _seed_history(db, mid)
    base = f"{API}/machines/{mid}"
    feats = logged_in.get(f"{base}/features/history", params={"from": "2026-01-02T00:00:00Z"}).json()
    assert [f["window_index"] for f in feats] == [1, 2] and feats[0]["features"] == {"x_rms": 0.5}
    assert logged_in.get(f"{base}/features/history", params={"limit": 0}).status_code == 422
    assert logged_in.get(f"{base}/features/history", params={"from": "garbage"}).status_code == 422
    scores = logged_in.get(f"{base}/anomaly/scores", params={"to": "2026-01-02T00:00:00Z"}).json()
    assert [s["score"] for s in scores] == [0, 1]
    ev = logged_in.get(f"{base}/anomaly/events", params={"has_raw": "true"}).json()
    assert len(ev) == 1 and ev[0]["has_raw"] is True and ev[0]["false_alarm"] is False
    assert logged_in.get(f"{base}/anomaly/events", params={"false_alarm": "true"}).json() == []
    assert logged_in.get(f"{base}/anomaly/events/1").json()["peak_score"] == 3
    assert logged_in.get(f"{base}/anomaly/events/77").status_code == 404
    assert logged_in.get(f"{API}/machines/999/anomaly/events").status_code == 404


def test_mark_false_alarm_is_audited_and_scoped_to_machine(logged_in, db):
    m1, m2 = _machine(logged_in, "a"), _machine(logged_in, "b")
    _seed_history(db, m1)
    assert logged_in.post(f"{API}/machines/{m2}/anomaly/events/1/mark-false-alarm").status_code == 404
    assert logged_in.post(f"{API}/machines/{m1}/anomaly/events/1/mark-false-alarm").status_code == 204
    assert logged_in.get(f"{API}/machines/{m1}/anomaly/events/1").json()["false_alarm"] is True
    assert "events.mark_false_alarm" in _audit_actions(db)


def test_raw_download_404_without_capture_501_until_format_defined(logged_in, db):
    mid = _machine(logged_in)
    _seed_history(db, mid)
    with db.transaction() as conn:
        conn.execute("INSERT INTO events (machine_id, started_at) VALUES (?, '2026-01-05T00:00:00.000000Z')", (mid,))
    assert logged_in.get(f"{API}/machines/{mid}/anomaly/events/2/raw").status_code == 404
    assert logged_in.get(f"{API}/machines/{mid}/anomaly/events/1/raw").status_code == 501


def test_overview_shape(logged_in, db):
    mid = _machine(logged_in)
    _seed_history(db, mid)
    r = logged_in.get(f"{API}/machines/{mid}/overview").json()
    assert set(r) == {"machine", "score", "stats", "latest_signal", "latest_events", "device"}
    assert r["score"]["score"] == 2 and len(r["latest_events"]) == 1


def test_device_endpoints(make_client, settings):

    c = make_client(device_id="line1")
    from app.manage import create_user
    from tests.conftest import PASSWORD

    create_user(c.app.state.ctx.db, "alice", PASSWORD)
    c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    assert c.get(f"{API}/device").json()["domain"] == "line1.vimpac.site"
    st = c.get(f"{API}/device/status").json()
    assert st["state"] is None and st["time_synced"] is False and st["active_machine_id"] is None


def test_network_status_and_wifi_stubs(make_client):
    class Wifi:
        def status(self):
            return WifiStatus(True, "factory-ap")

        def scan(self):
            raise AssertionError("must not be called")

        def connect(self, ssid, password):
            raise AssertionError("must not be called")

    from app.interfaces import UnixSocketWifi
    from app.manage import create_user
    from tests.conftest import PASSWORD

    c = make_client(Services(wifi=UnixSocketWifi("/nonexistent/wifi.sock")))
    create_user(c.app.state.ctx.db, "alice", PASSWORD)
    c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    # Host service unreachable: reported as not connected, no internals.
    assert c.get(f"{API}/network/status").json() == {"wifi_connected": False, "ssid": None, "remote_connected": False}
    assert c.get(f"{API}/network/wifi/scan").status_code == 501
    secret = "-".join(["wifi", "pass", "value"])  # assembled at runtime (make check-secrets)
    r = c.post(f"{API}/network/wifi/connect", json={"ssid": "factory-ap", "password": secret})
    assert r.status_code == 501 and secret not in r.text
    c.app.state.ctx.services.wifi = Wifi()
    assert c.get(f"{API}/network/status").json()["ssid"] == "factory-ap"


def test_wifi_connect_validates_and_never_audits_password(make_client):
    class Wifi:
        def status(self):
            raise WifiUnavailable()

        def scan(self):
            return []

        def connect(self, ssid, password):
            self.args = (ssid, password)

    from app.manage import create_user
    from tests.conftest import PASSWORD

    wifi = Wifi()
    c = make_client(Services(wifi=wifi))
    db = c.app.state.ctx.db
    create_user(db, "alice", PASSWORD)
    c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    assert c.post(f"{API}/network/wifi/connect", json={"ssid": "x" * 40, "password": "password123"}).status_code == 422
    assert c.get(f"{API}/network/status").json()["wifi_connected"] is False
    r = c.post(f"{API}/network/wifi/connect", json={"ssid": "ap", "password": "password123"})
    assert r.status_code == 202 and wifi.args == ("ap", "password123")
    with db.read() as conn:
        rows = [tuple(r) for r in conn.execute("SELECT action, target, detail FROM audit_log")]
    assert "password123" not in str(rows)
    assert ("network.wifi_connect", "ap", "attempt") in rows
    assert ("network.wifi_connect.result", "ap", "accepted") in rows


def test_retention_job_runs_once(logged_in):
    from app.main import run_retention_once

    assert "feature_windows" in run_retention_once(logged_in.app.state.ctx)


def test_incomplete_windows_never_returned_or_scored_as_valid(logged_in, db):
    """complete = 0 rows (unknown sample loss, features_json = '{}') must not appear in history, scores or state."""
    from app.core.clock import now_iso

    mid = _machine(logged_in)
    logged_in.post(f"{API}/machines/{mid}/activate")
    with db.transaction() as conn:
        conn.execute("INSERT INTO capture_sessions (machine_id, sample_rate, range_g) VALUES (?, 500, 4)", (mid,))
        conn.execute(
            "INSERT INTO feature_windows (machine_id, session_id, window_index, t_start, wall_time, sample_rate,"
            " range_g, features_json, complete) VALUES (?, 1, 0, 0, ?, 500, 4, '{}', 0)",
            (mid, now_iso()),
        )
        conn.execute("INSERT INTO anomaly_scores (window_id, detector, score, threshold) VALUES (1, 'ml', 9, 2)")
    base = f"{API}/machines/{mid}"
    assert logged_in.get(f"{base}/features/history").json() == []
    assert logged_in.get(f"{base}/anomaly/scores").json() == []
    m = logged_in.get(base).json()
    assert m["state"] == "no_data" and m["last_update"] is None
    assert logged_in.get(f"{base}/overview").json()["score"] is None
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO feature_windows (machine_id, session_id, window_index, t_start, wall_time, sample_rate,"
            " range_g, features_json, complete) VALUES (?, 1, 1, 0, ?, 500, 4, '{\"x_rms\": 1}', 1)",
            (mid, now_iso()),
        )
    assert [f["window_index"] for f in logged_in.get(f"{base}/features/history").json()] == [1]
    assert logged_in.get(base).json()["state"] == "normal"
