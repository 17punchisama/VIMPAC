"""Train XGBoost and 1D-CNN together on FFT features and export both as ONNX (multi-class).

Usage: python train_all.py <csv_dir_or_file> [...] [--out models] [--all] [--epochs 40]
  --all : after evaluating on held-out recordings, refit on every recording before export.
Outputs: <out>/xgboost.onnx, <out>/cnn1d.onnx, <out>/meta.json  (copy them to ml/models/ for the Pi)

Classes (CSV `label` column, see fft_features.label_to_class): normal, unbalance, looseness, others.
Only classes that have recordings are trained; meta.json `classes` lists exactly those, in that order, and the
dashboard maps them to Normal / Unbalance / Foundation looseness / Others. Recordings labelled still/noise are skipped.
Held-out evaluation keeps whole recordings out (overlapping windows never cross the split).
"""
import argparse
import json
import random
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
import torch.nn as nn
from onnxmltools import convert_xgboost
from onnxmltools.convert.common.data_types import FloatTensorType
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.utils.class_weight import compute_sample_weight
from torch.utils.data import DataLoader, TensorDataset
from xgboost import XGBClassifier

import fft_features as F

SEED = 42
MIN_RECORDINGS_WARN = 5


class Cnn1D(nn.Module):
    def __init__(self, n_classes: int):
        super().__init__()
        self.body = nn.Sequential(
            nn.Conv1d(3, 16, 5, padding=2), nn.BatchNorm1d(16), nn.ReLU(), nn.MaxPool1d(2),
            nn.Conv1d(16, 32, 3, padding=1), nn.BatchNorm1d(32), nn.ReLU(), nn.MaxPool1d(2),
            nn.AdaptiveAvgPool1d(1), nn.Flatten(),
            nn.Linear(32, 16), nn.ReLU(), nn.Dropout(0.3), nn.Linear(16, n_classes),
        )

    def forward(self, x):
        return self.body(x)


def collect(paths):
    files = []
    for p in map(Path, paths):
        files += sorted(p.rglob("*.csv")) if p.is_dir() else [p]
    recs = []
    for f in files:
        if f.name.endswith("_fft_spectrum.csv"):
            continue
        for r in F.read_recordings(str(f)):
            if r["label"] is None or len(r["data"]) < F.WINDOW:
                print(f"skip {r['name']}")
                continue
            print(f"{r['name']}: class={F.LABELS[r['label']]} orig_rate={r['rate']:.0f} Hz")
            recs.append(r)
    return recs


def use_present_classes(recs):
    """Re-index labels to 0..k-1 over the classes that actually have recordings. Returns (classes, recs)."""
    present = sorted({r["label"] for r in recs})
    classes = [F.LABELS[i] for i in present]
    remap = {old: new for new, old in enumerate(present)}
    for r in recs:
        r["label"] = remap[r["label"]]
    for i, c in enumerate(classes):
        n = sum(1 for r in recs if r["label"] == i)
        if n < MIN_RECORDINGS_WARN:
            print(f"WARNING: only {n} recording(s) of '{c}'; collect at least {MIN_RECORDINGS_WARN} (different days/loads)")
    return classes, recs


def split(recs, n_classes):
    """Hold out whole recordings per class so overlapping windows never cross the split."""
    rng = random.Random(SEED)
    train, test = [], []
    for c in range(n_classes):
        rs = [r for r in recs if r["label"] == c]
        rng.shuffle(rs)
        if len(rs) < 2:
            print(f"WARNING: <2 recordings of class #{c}, cannot hold any out")
            train += rs
        else:
            k = max(1, round(0.2 * len(rs)))
            test += rs[:k]
            train += rs[k:]
    return train, test


def fit_xgb(X, y):
    m = XGBClassifier(n_estimators=100, max_depth=4, learning_rate=0.05, random_state=SEED)
    return m.fit(X, y, sample_weight=compute_sample_weight("balanced", y))


def fit_cnn(X, y, epochs, n_classes):
    torch.manual_seed(SEED)
    counts = np.bincount(y, minlength=n_classes)
    w = torch.tensor(counts.sum() / (n_classes * np.maximum(counts, 1)), dtype=torch.float32)
    model, loss_fn = Cnn1D(n_classes), nn.CrossEntropyLoss(weight=w)
    opt = torch.optim.Adam(model.parameters(), lr=1e-3)
    dl = DataLoader(TensorDataset(torch.tensor(X), torch.tensor(y, dtype=torch.long)), batch_size=16, shuffle=True)
    for ep in range(epochs):
        model.train()
        tot = 0.0
        for bx, by in dl:
            opt.zero_grad()
            loss = loss_fn(model(bx), by)
            loss.backward()
            opt.step()
            tot += loss.item()
        if (ep + 1) % 10 == 0:
            print(f"  cnn epoch {ep + 1}/{epochs} loss {tot / len(dl):.4f}")
    return model.eval()


def cnn_predict(model, X):
    with torch.no_grad():
        return torch.softmax(model(torch.tensor(X)), dim=1).numpy()


def report(name, y, proba, classes):
    pred = proba.argmax(1)
    labels = list(range(len(classes)))
    print(f"\n--- {name} on held-out recordings ---")
    print(confusion_matrix(y, pred, labels=labels))
    print(classification_report(y, pred, labels=labels, target_names=classes, zero_division=0))


def xgb_matrix(probs, n_classes):
    """onnxruntime returns the XGBoost probabilities as a list of {class_index: p} dicts (zipmap)."""
    if isinstance(probs, list):
        return np.array([[p[i] for i in range(n_classes)] for p in probs])
    return np.asarray(probs)


def export(xgb, cnn, out: Path, Xc, Xg, classes):
    out.mkdir(parents=True, exist_ok=True)
    k = len(classes)
    onx = convert_xgboost(xgb, initial_types=[("input", FloatTensorType([None, F.N_XGB_FEATURES]))], target_opset=15)
    (out / "xgboost.onnx").write_bytes(onx.SerializeToString())
    torch.onnx.export(cnn, torch.zeros(1, 3, F.N_BINS), str(out / "cnn1d.onnx"), input_names=["input"],
                      output_names=["logits"], dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
                      opset_version=17, dynamo=False)
    # verify the ONNX files reproduce the native models
    s = ort.InferenceSession(str(out / "xgboost.onnx"))
    probs = xgb_matrix(s.run(None, {"input": Xg[:64]})[1], k)
    print("xgboost.onnx max diff:", float(np.abs(probs - xgb.predict_proba(Xg[:64])).max()))
    s = ort.InferenceSession(str(out / "cnn1d.onnx"))
    lg = s.run(None, {"input": Xc[:64]})[0]
    p = np.exp(lg - lg.max(1, keepdims=True))
    p /= p.sum(1, keepdims=True)
    print("cnn1d.onnx max diff:", float(np.abs(p - cnn_predict(cnn, Xc[:64])).max()))
    (out / "meta.json").write_text(json.dumps({
        "classes": classes, "fs_hz": F.FS, "window": F.WINDOW, "step": F.STEP, "n_bins": F.N_BINS,
        "n_bands": F.N_BANDS, "xgboost": {"input": [None, F.N_XGB_FEATURES], "output": "probabilities"},
        "cnn1d": {"input": [None, 3, F.N_BINS], "output": "logits (apply softmax)"},
        "preprocess": "fft_features.py: DC removed, Hann, rfft magnitude*2/N per axis; cnn=log1p(spectrum)",
    }, indent=2))


def train(paths, out, epochs=40, refit_all=False, verbose=True):
    recs = collect(paths)
    if len({r["label"] for r in recs}) < 2:
        raise SystemExit("need recordings of at least two classes (normal plus one fault class)")
    classes, recs = use_present_classes(recs)
    k = len(classes)
    train_recs, test = split(recs, k)
    Xc, Xg, y, _ = F.build(train_recs)
    print(f"\nclasses: {classes}\ntrain windows: {len(y)} {np.bincount(y, minlength=k).tolist()}  | held-out recordings: {len(test)}")

    xgb, cnn = fit_xgb(Xg, y), fit_cnn(Xc, y, epochs, k)
    if test:
        Tc, Tg, ty, _ = F.build(test)
        if verbose:
            report("XGBoost", ty, xgb.predict_proba(Tg), classes)
            report("1D-CNN", ty, cnn_predict(cnn, Tc), classes)
    if refit_all:
        Xc, Xg, y, _ = F.build(recs)
        xgb, cnn = fit_xgb(Xg, y), fit_cnn(Xc, y, epochs, k)
    export(xgb, cnn, Path(out), Xc, Xg, classes)
    print(f"\nexported to {out}/")
    return classes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--out", default="models")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--epochs", type=int, default=40)
    a = ap.parse_args()
    train(a.paths, a.out, a.epochs, a.all)


if __name__ == "__main__":
    main()
