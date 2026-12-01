"""End to end on SYNTHETIC data: collect-format CSV -> prototype/train_all.py -> ONNX -> the API's Predictor.

Proves the four-class plumbing (label mapping, training, export, loading, mapping to dashboard names). It says
nothing about accuracy on real machines: the synthetic signals are far easier than real ones. Models trained
here must never be copied to ml/models/.

Run (needs torch, xgboost, onnxmltools, scikit-learn, pandas, onnxruntime; not part of the Pi image):
    python -m pytest ml/tests -q
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
import pytest

for mod in ("torch", "xgboost", "onnxmltools", "sklearn", "pandas", "onnxruntime"):
    pytest.importorskip(mod)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "prototype"))
sys.path.insert(0, str(ROOT / "apps" / "api"))

import fft_features as F  # noqa: E402
import train_all  # noqa: E402

from app.models.predictor import Predictor  # noqa: E402

FS_CSV = 1000.0
SECONDS = 24


def synth(kind: str, rng: np.random.Generator) -> np.ndarray:
    """(n, 3) velocity in mm/s at 1 kHz with a signature per machine condition."""
    n = int(SECONDS * FS_CSV)
    t = np.arange(n) / FS_CSV
    f1 = rng.uniform(22, 30)  # shaft frequency
    ph = rng.uniform(0, 6.28, size=(3, 4))
    ax_gain = rng.uniform(0.7, 1.3, size=3)

    def tone(f, amp, k):
        return np.column_stack([amp * ax_gain[a] * np.sin(2 * np.pi * f * t + ph[a, k]) for a in range(3)])

    noise = 0.12 * rng.standard_normal((n, 3))
    if kind == "normal":
        return tone(f1, rng.uniform(0.3, 0.6), 0) + noise
    if kind == "unbalance":
        v = tone(f1, rng.uniform(2.5, 4.0), 0) + tone(2 * f1, 0.2, 1) + noise
        v[:, 2] *= 0.3  # mostly radial
        return v
    if kind == "looseness":
        return tone(f1, rng.uniform(0.8, 1.2), 0) + tone(2 * f1, rng.uniform(1.0, 1.6), 1) + tone(3 * f1, 0.9, 2) + tone(0.5 * f1, 0.7, 3) + noise
    # others: broadband energy in the upper band (bearing-like), small 1x
    band = np.fft.irfft(
        np.where((np.fft.rfftfreq(n, 1 / FS_CSV) > 110) & (np.fft.rfftfreq(n, 1 / FS_CSV) < 190), 1.0, 0.0)[:, None]
        * np.fft.rfft(rng.standard_normal((n, 3)), axis=0),
        n=n,
        axis=0,
    )
    return tone(f1, 0.4, 0) + 0.6 * band / band.std() + noise


def write_csv(path: Path, kinds: list[str], per_class: int, seed: int) -> None:
    rng = np.random.default_rng(seed)
    t = np.arange(int(SECONDS * FS_CSV)) / FS_CSV
    sid = 1000
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["timestamp", "vx_mms", "vy_mms", "vz_mms", "sample_id", "label"])
        for kind in kinds:
            for _ in range(per_class):
                sid += 1
                v = synth(kind, rng)
                w.writerows((f"{t[i]:.4f}", f"{v[i, 0]:.4f}", f"{v[i, 1]:.4f}", f"{v[i, 2]:.4f}", sid, kind) for i in range(len(t)))


def accuracy_by_class(pred: Predictor, kinds: list[str], seed: int) -> dict[str, dict[str, float]]:
    """Per class and per model: share of windows from unseen synthetic recordings that get the right label."""
    rng = np.random.default_rng(seed)
    names = {"normal": "Normal", "unbalance": "Unbalance", "looseness": "Foundation looseness", "others": "Others"}
    out = {}
    for kind in kinds:
        hits = {"cnn": 0, "xgb": 0}
        total = 0
        for _ in range(4):
            data, _ = F.to_common_rate(synth(kind, rng), np.arange(int(SECONDS * FS_CSV)) / FS_CSV)
            for win in F.windows(data):
                r = pred.predict(win)
                for m in hits:
                    hits[m] += r[m]["label"] == names[kind]
                total += 1
        out[kind] = {m: h / total for m, h in hits.items()}
    return out


def test_label_mapping_covers_the_four_dashboard_classes():
    assert F.LABELS == ["normal", "unbalance", "looseness", "others"]
    assert [F.label_to_class(x) for x in ("normal", "Normal_run2", "unbalance", "Imbalance", "looseness", "loose_bolt", "others", "wear")] == [0, 0, 1, 1, 2, 2, 3, 3]
    assert F.label_to_class("noise") is None and F.label_to_class("still") is None


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    d = tmp_path_factory.mktemp("synthetic")
    write_csv(d / "train.csv", F.LABELS, per_class=6, seed=1)
    out = d / "models"
    classes = train_all.train([str(d / "train.csv")], str(out), epochs=25, verbose=False)
    return classes, out


def test_trains_exports_and_the_api_predictor_separates_the_four_classes(trained):
    classes, out = trained
    assert classes == F.LABELS
    pred = Predictor.load(str(out))
    assert pred is not None and pred.classes == F.LABELS
    acc = accuracy_by_class(pred, F.LABELS, seed=99)  # fresh recordings the models never saw
    print(acc)
    # Tiny synthetic training set (6 recordings per class): XGBoost may swap a whole unseen recording between the
    # two harmonic classes, so the bar per class is loose and the average is what proves the plumbing.
    scores = [a for per_model in acc.values() for a in per_model.values()]
    assert min(scores) >= 0.6 and sum(scores) / len(scores) >= 0.85, acc
    assert all(per_model["cnn"] >= 0.8 for per_model in acc.values()), acc


def test_probabilities_are_four_way_and_sum_to_one(trained):
    _, out = trained
    pred = Predictor.load(str(out))
    rng = np.random.default_rng(5)
    data, _ = F.to_common_rate(synth("unbalance", rng), np.arange(int(SECONDS * FS_CSV)) / FS_CSV)
    r = pred.predict(data[:768])
    for k in ("cnn", "xgb"):
        assert set(r[k]["probs"]) == {"Normal", "Unbalance", "Foundation looseness", "Others"}
        assert sum(r[k]["probs"].values()) == pytest.approx(1.0, abs=1e-3)


def test_a_subset_of_classes_still_trains_and_loads(tmp_path):
    kinds = ["normal", "unbalance"]
    write_csv(tmp_path / "two.csv", kinds, per_class=4, seed=3)
    classes = train_all.train([str(tmp_path / "two.csv")], str(tmp_path / "m"), epochs=8, verbose=False)
    assert classes == kinds
    pred = Predictor.load(str(tmp_path / "m"))
    assert pred is not None and pred.classes == kinds
    r = pred.predict(np.random.default_rng(0).standard_normal((600, 3)))
    assert r["cnn"]["label"] in ("Normal", "Unbalance") and r["cnn"]["probs"]["Others"] == 0.0
