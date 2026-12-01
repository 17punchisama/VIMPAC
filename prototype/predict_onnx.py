"""Predict the machine condition (classes in models/meta.json, e.g. normal/unbalance/looseness/others) from a vibration CSV
with the two ONNX models (XGBoost + 1D-CNN).

Library : from predict_onnx import Predictor; Predictor("models").predict("file.csv") -> dict
CLI     : python predict_onnx.py <file_or_dir> [...] [--models models] [--json]
The two models are reported separately; `agree` tells whether their verdicts match.
CSV columns: timestamp, vx_mms, vy_mms, vz_mms (label/sample_id optional).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort

import fft_features as F


class Predictor:
    def __init__(self, models_dir: str = "models"):
        d = Path(models_dir)
        self.meta = json.loads((d / "meta.json").read_text())
        self.classes = self.meta["classes"]
        if self.meta["fs_hz"] != F.FS or self.meta["window"] != F.WINDOW or self.meta["n_bins"] != F.N_BINS:
            raise RuntimeError("models/meta.json does not match fft_features.py settings; retrain or sync")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        self.xgb = ort.InferenceSession(str(d / "xgboost.onnx"), opts, providers=["CPUExecutionProvider"])
        self.cnn = ort.InferenceSession(str(d / "cnn1d.onnx"), opts, providers=["CPUExecutionProvider"])

    def _xgb_p(self, X: np.ndarray) -> np.ndarray:
        probs = self.xgb.run(None, {"input": X})[1]
        if isinstance(probs, list):  # list of {class_index: p} dicts
            return np.array([[p[i] for i in range(len(self.classes))] for p in probs])
        return np.asarray(probs)

    def _cnn_p(self, X: np.ndarray) -> np.ndarray:
        lg = self.cnn.run(None, {"input": X})[0]
        e = np.exp(lg - lg.max(1, keepdims=True))
        return e / e.sum(1, keepdims=True)

    def _summary(self, p: np.ndarray) -> dict:
        """p: (windows, classes). Verdict = class with the highest mean probability over all windows."""
        mean = p.mean(axis=0)
        votes = np.bincount(p.argmax(1), minlength=len(self.classes)) / len(p)
        return {"verdict": self.classes[int(mean.argmax())],
                "mean_p": {c: round(float(m), 4) for c, m in zip(self.classes, mean)},
                "window_share": {c: round(float(v), 4) for c, v in zip(self.classes, votes)}}

    def predict(self, csv_path: str) -> dict:
        recs = F.read_recordings(csv_path)
        recs = [r for r in recs if len(r["data"]) >= F.WINDOW]
        if not recs:
            raise ValueError(f"{csv_path}: no recording has at least {F.WINDOW} samples at {F.FS:.0f} Hz")
        xc, xg = [], []
        for r in recs:
            for w in F.windows(r["data"]):
                s = F.spectrum(w)
                xc.append(F.cnn_input(s)); xg.append(F.xgb_input(s))
        data = np.concatenate([r["data"] for r in recs])
        px, pc = self._xgb_p(np.array(xg)), self._cnn_p(np.array(xc))
        out = {
            "file": Path(csv_path).name,
            "window_count": len(xg),
            "source_rate_hz": round(float(np.mean([r["rate"] for r in recs])), 1),
            "xgboost": self._summary(px),
            "cnn1d": self._summary(pc),
            "rms_mms": {a: round(float(np.sqrt(np.mean(data[:, i] ** 2))), 4) for i, a in enumerate(("vx", "vy", "vz"))},
        }
        out["agree"] = out["xgboost"]["verdict"] == out["cnn1d"]["verdict"]
        out["classes"] = self.classes
        return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--models", default="models")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    pred = Predictor(a.models)
    files: list[Path] = []
    for p in map(Path, a.paths):
        files += sorted(p.rglob("*.csv")) if p.is_dir() else [p]
    for f in files:
        if f.name.endswith("_fft_spectrum.csv"):
            continue
        try:
            r = pred.predict(str(f))
        except ValueError as e:
            print(e)
            continue
        if a.json:
            print(json.dumps(r, ensure_ascii=False))
        else:
            x, c = r["xgboost"], r["cnn1d"]
            share = lambda m: " ".join(f"{k} {v:.0%}" for k, v in m["window_share"].items())
            print(f"{r['file']} ({r['window_count']} windows, {r['source_rate_hz']:.0f} Hz)\n"
                  f"  XGBoost : {x['verdict'].upper():10s} windows: {share(x)}\n"
                  f"  1D-CNN  : {c['verdict'].upper():10s} windows: {share(c)}\n"
                  f"  {'models agree' if r['agree'] else 'MODELS DISAGREE'} | RMS mm/s {r['rms_mms']}")


if __name__ == "__main__":
    main()
