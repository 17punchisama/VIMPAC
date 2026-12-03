"""Preview graphs and deletion of saved training recordings."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from app.collect.manager import CollectManager
from app.collect.recorder import append_csv
from app.interfaces import Services
from tests.conftest import API
from tests.test_collect import sign_in

FS = 1000.0
TONE_HZ = 25.0


def save(directory: Path, name: str, sample_id: int, amplitude: float) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    t = np.arange(6000) / FS
    v = amplitude * np.sin(2 * np.pi * TONE_HZ * t)
    append_csv(
        directory / name,
        [(f"{a:.4f}", f"{b:.4f}", "0.0", "0.0", sample_id, "normal") for a, b in zip(t, v, strict=True)],
    )
    meta = {"sample_id": sample_id, "label": "normal", "file": name, "duration_s": 6, "rows": len(t)}
    with (directory / (name + ".meta.jsonl")).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(meta) + "\n")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    d = tmp_path / "collect"
    save(d, "run.csv", 1, 2.0)
    save(d, "run.csv", 2, 5.0)
    return d


@pytest.fixture
def client(make_client, folder):
    c = make_client(Services(collect=CollectManager(str(folder))))
    sign_in(c, "bob")
    return c


def url(sample_id: int, name: str = "run.csv") -> str:
    return f"{API}/collect/files/{name}/recordings/{sample_id}"


def test_preview_has_whole_waveform_and_spectrum_of_that_recording(client):
    body = client.get(url(2) + "/preview").json()
    assert body["sample_rate_hz"] == pytest.approx(FS, rel=0.01)
    x = body["stats"]["x"]
    assert x["max"] == pytest.approx(5.0, abs=0.01) and x["min"] == pytest.approx(-5.0, abs=0.01)
    assert x["mean"] == pytest.approx(0.0, abs=0.01) and x["rms"] == pytest.approx(5.0 / np.sqrt(2), abs=0.01)
    assert body["stats"]["y"] == {"min": 0.0, "max": 0.0, "mean": 0.0, "rms": 0.0}
    wave = body["time"]
    assert len(wave["t"]) == len(wave["x"]) == 2000 and wave["t"] == sorted(wave["t"])
    assert wave["t"][0] == 0 and wave["t"][-1] == pytest.approx(6.0, abs=0.01)  # the whole 6 s recording
    assert max(wave["x"]) == pytest.approx(5.0, abs=0.05) and min(wave["x"]) == pytest.approx(-5.0, abs=0.05)
    spec = body["spectrum"]
    peak = int(np.argmax(spec["x"]))
    assert spec["hz"][peak] == pytest.approx(TONE_HZ, abs=0.3)
    assert spec["x"][peak] == pytest.approx(5.0, rel=0.2)
    assert 199 < max(spec["hz"]) <= 200
    assert client.get(url(99) + "/preview").status_code == 404
    assert client.get(url(1, "missing.csv") + "/preview").status_code == 404


def test_delete_removes_one_recording_then_the_files(client, folder):
    assert client.delete(url(1)).status_code == 204
    listed = client.get(f"{API}/collect/recordings").json()
    assert [r["sample_id"] for r in listed["recordings"]] == [2] and listed["counts"] == {"normal": 1}
    lines = (folder / "run.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("timestamp") and len(lines) == 6001
    assert client.delete(url(1)).status_code == 404
    assert client.delete(url(2)).status_code == 204
    assert list(folder.iterdir()) == []
    assert "collect.delete" in client.get(f"{API}/audit").text


def test_delete_refused_while_recording(client):
    client.app.state.ctx.services.collect._st["state"] = "recording"
    r = client.delete(url(1))
    assert r.status_code == 409 and r.json()["code"] == "collect_busy"
