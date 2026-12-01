"""ONNX predictor for the XGBoost and 1D-CNN models (onnxruntime is imported lazily).

`Predictor.load()` returns None, never raises, when the models folder, onnxruntime or the files are missing or
do not match fft_features: the rest of the device keeps working and the dashboard says "no model".
Class names come from models/meta.json (`classes`); `to_ui` maps them to the dashboard's four names.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from app.models import fft_features as F

log = logging.getLogger("vimpac.models")

UI_NAMES = ("Normal", "Unbalance", "Foundation looseness", "Others")


def ui_name(cls: str) -> str:
    c = cls.strip().lower()
    if c.startswith("normal"):
        return "Normal"
    if c.startswith("unbalance") or c.startswith("imbalance"):
        return "Unbalance"
    if c.startswith("loose") or "looseness" in c:
        return "Foundation looseness"
    return "Others"  # abnormal, wear, others, ... : the model has no finer class


def to_ui(probs: np.ndarray, classes: list[str]) -> dict[str, Any]:
    """Class probabilities -> {label, confidence, probs} with the dashboard's four class names."""
    out = dict.fromkeys(UI_NAMES, 0.0)
    for p, c in zip(probs, classes, strict=True):
        out[ui_name(c)] += float(p)
    label = max(out, key=lambda k: out[k])
    return {"label": label, "confidence": round(out[label], 4), "probs": {k: round(v, 4) for k, v in out.items()}}


class Predictor:
    def __init__(self, classes: list[str], xgb: Any, cnn: Any) -> None:
        self.classes = classes
        self._xgb = xgb
        self._cnn = cnn

    @classmethod
    def load(cls, models_dir: str) -> Predictor | None:
        d = Path(models_dir)
        try:
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            if meta["fs_hz"] != F.FS or meta["window"] != F.WINDOW or meta["n_bins"] != F.N_BINS:
                log.error("models/meta.json does not match app.models.fft_features: models disabled")
                return None
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1  # leave the other cores to the sensor loop
            prov = ["CPUExecutionProvider"]
            xgb = ort.InferenceSession(str(d / "xgboost.onnx"), opts, providers=prov)
            cnn_s = ort.InferenceSession(str(d / "cnn1d.onnx"), opts, providers=prov)
            return cls([str(c) for c in meta["classes"]], xgb, cnn_s)
        except Exception as exc:  # noqa: BLE001 - any problem means "no model", logged by type only
            log.warning("models not loaded (%s)", type(exc).__name__)
            return None

    def _xgb_probs(self, x: np.ndarray) -> np.ndarray:
        raw = self._xgb.run(None, {"input": x})[1]
        if isinstance(raw, list):  # list of {class_index: p}
            return np.array([[row[i] for i in sorted(row)] for row in raw], dtype=float)
        return np.asarray(raw, dtype=float)

    def _cnn_probs(self, x: np.ndarray) -> np.ndarray:
        lg = self._cnn.run(None, {"input": x})[0]
        e = np.exp(lg - lg.max(axis=1, keepdims=True))
        return np.asarray(e / e.sum(axis=1, keepdims=True), dtype=float)

    def predict(self, velocity: np.ndarray) -> dict[str, dict[str, Any]] | None:
        """velocity: (n, 3) mm/s at FS Hz, n >= WINDOW. Mean over its windows. None when too short."""
        wins = F.windows(velocity)
        if not wins:
            return None
        specs = [F.spectrum(w) for w in wins]
        xc = np.array([F.cnn_input(s) for s in specs])
        xg = np.array([F.xgb_input(s) for s in specs])
        return {
            "cnn": to_ui(self._cnn_probs(xc).mean(axis=0), self.classes),
            "xgb": to_ui(self._xgb_probs(xg).mean(axis=0), self.classes),
        }
