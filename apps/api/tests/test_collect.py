"""Collect endpoints and manager, with a fake recorder child process (no sensor needed)."""

from __future__ import annotations

import io
import sys
import time
import zipfile
from pathlib import Path

import pytest

from app.collect.manager import CollectManager
from app.collect.recorder import safe_csv_name
from app.interfaces import Services
from app.manage import create_user
from tests.conftest import API, PASSWORD

FAKE = r"""
import json, sys, time
from pathlib import Path
a = dict(x[2:].split("=", 1) for x in sys.argv[1:])
P = "@@VIMPAC "
def emit(**k): print(P + json.dumps(k), flush=True)
emit(event="state", state="calibrating")
if a["--label"] if False else a["label"] == "badcal":
    emit(event="error", message="calibration_failed"); sys.exit(2)
emit(event="state", state="waiting")
if sys.stdin.readline().strip() != "record":
    emit(event="error", message="cancelled"); sys.exit(3)
emit(event="state", state="recording")
time.sleep(0.3)
emit(event="state", state="saving")
d = Path(a["dir"]); d.mkdir(exist_ok=True)
(d / a["filename"]).open("a").write("timestamp,vx_mms,vy_mms,vz_mms,sample_id,label\n0,1,2,3,7,%s\n" % a["label"])
meta = {"sample_id": 7, "label": a["label"], "machine": a["machine"] or None, "file": a["filename"],
        "duration_s": float(a["duration"]), "rows": 1, "recorded_at": "2026-12-01T00:00:00Z",
        "clock_plausible": True, "rms_mms": [1, 2, 3]}
(d / (a["filename"] + ".meta.jsonl")).open("a").write(json.dumps(meta) + "\n")
emit(event="done", result=meta)
"""


@pytest.fixture
def fake_cmd(tmp_path: Path):
    script = tmp_path / "fake_recorder.py"
    script.write_text(FAKE.replace('a["--label"] if False else a["label"]', 'a["label"]'), encoding="utf-8")
    # argv entries look like --key=value; the fake strips the leading "--"
    return lambda args: [sys.executable, "-u", str(script), *args]


def sign_in(c, name: str) -> None:
    create_user(c.app.state.ctx.db, name, PASSWORD)
    creds = {"username": name}
    creds["password"] = PASSWORD
    r = c.post(f"{API}/auth/login", json=creds)
    assert r.status_code == 200


@pytest.fixture
def client(make_client, tmp_path, fake_cmd):
    c = make_client(Services(collect=CollectManager(str(tmp_path / "collect"), command=fake_cmd)))
    sign_in(c, "bob")
    return c


def wait_state(c, state: str, timeout: float = 8.0) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        st = c.get(f"{API}/collect/status").json()
        if st["state"] == state:
            return st
        time.sleep(0.05)
    raise AssertionError(f"never reached {state}: {st}")


def test_requires_login(app_client):
    for path in ("/collect/status", "/collect/recordings", "/collect/archive.zip", "/collect/files/a.csv"):
        assert app_client.get(API + path).status_code == 401
    assert app_client.post(API + "/collect", json={"label": "normal", "duration_s": 10}).status_code == 401


def test_full_flow_two_steps(client):
    assert client.get(f"{API}/collect/status").json()["state"] == "idle"
    r = client.post(
        f"{API}/collect", json={"label": "Normal", "duration_s": 10, "filename": "run1", "machine": "Pump 1"}
    )
    assert r.status_code == 202
    wait_state(client, "waiting")
    # a second start while busy is refused
    assert client.post(f"{API}/collect", json={"label": "normal", "duration_s": 10}).status_code == 409
    assert client.post(f"{API}/collect/record").status_code == 202
    done = wait_state(client, "done")
    assert done["result"]["filename"] == "run1.csv" and done["result"]["label"] == "normal"
    assert done["result"]["machine"] == "Pump 1" and done["result"]["size_bytes"] > 0
    ov = client.get(f"{API}/collect/recordings").json()
    assert ov["counts"] == {"normal": 1} and ov["recordings"][0]["rows"] == 1
    # a new recording is possible after done
    assert client.post(f"{API}/collect", json={"label": "unbalance", "duration_s": 5}).status_code == 202
    wait_state(client, "waiting")
    assert client.post(f"{API}/collect/cancel").status_code == 200
    assert client.get(f"{API}/collect/status").json()["state"] == "idle"


def test_record_only_when_waiting_and_cancel_only_when_busy(client):
    assert client.post(f"{API}/collect/record").status_code == 409
    assert client.post(f"{API}/collect/cancel").status_code == 409


def test_worker_error_is_reported_as_a_code(client):
    client.post(f"{API}/collect", json={"label": "badcal", "duration_s": 5})
    st = wait_state(client, "error")
    assert st["message"] == "calibration_failed"


def test_validation_and_unknown_fields(client):
    bad = [
        {"label": "normal", "duration_s": 4},
        {"label": "normal", "duration_s": 601},
        {"label": "no spaces", "duration_s": 10},
        {"label": "normal", "duration_s": 10, "extra": 1},
    ]
    for body in bad:
        assert client.post(f"{API}/collect", json=body).status_code == 422


def test_download_validates_name_and_audits(client, tmp_path):
    client.post(f"{API}/collect", json={"label": "normal", "duration_s": 5, "filename": "a.csv"})
    wait_state(client, "waiting")
    client.post(f"{API}/collect/record")
    wait_state(client, "done")
    ok = client.get(f"{API}/collect/files/a.csv")
    assert ok.status_code == 200 and ok.text.startswith("timestamp,")
    for name in ("a.csv.meta.jsonl", "..%2F..%2Fetc%2Fpasswd", ".hidden.csv", "missing.csv", "a.txt"):
        assert client.get(f"{API}/collect/files/{name}").status_code in (404, 422)
    z = client.get(f"{API}/collect/archive.zip")
    assert z.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert names == ["a.csv", "a.csv.meta.jsonl"]
    with client.app.state.ctx.db.read() as conn:
        actions = {r["action"] for r in conn.execute("SELECT action FROM audit_log")}
    assert {"collect.start", "collect.record", "collect.download"} <= actions


def test_storage_guard(make_client, tmp_path, fake_cmd):
    mgr = CollectManager(str(tmp_path / "c2"), command=fake_cmd, min_free_bytes=10**15)
    c = make_client(Services(collect=mgr))
    sign_in(c, "carol")
    r = c.post(f"{API}/collect", json={"label": "normal", "duration_s": 10})
    assert r.status_code == 507 and r.json()["code"] == "insufficient_storage"


def test_waiting_timeout_releases_the_sensor(tmp_path, fake_cmd):
    clock = [0.0]
    mgr = CollectManager(str(tmp_path / "c3"), command=fake_cmd, monotonic=lambda: clock[0], wait_timeout_s=60)
    mgr.start("normal", 10, "t.csv", None)
    end = time.time() + 8
    while mgr.status()["state"] != "waiting" and time.time() < end:
        time.sleep(0.05)
    clock[0] = 61.0
    assert mgr.status()["state"] == "idle"


def test_safe_csv_name():
    assert safe_csv_name("../../etc/passwd") == "passwd.csv"
    assert safe_csv_name("a b/c d") == "c_d.csv"
    assert safe_csv_name("") == "vibration_data.csv"
    assert safe_csv_name(".csv") == "vibration_data.csv"
    assert safe_csv_name("run.CSV") == "run.CSV"
    assert len(safe_csv_name("x" * 200)) <= 80
