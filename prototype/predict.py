"""Predict normal/abnormal from CSV files sent from the Pi.

Usage: python predict.py <file_or_dir> [...] [--model xgboost_vibration_model.json]
Input CSV needs: timestamp, vx_mms, vy_mms, vz_mms (label column optional).
"""
import sys
from pathlib import Path

import numpy as np
from xgboost import XGBClassifier

from vib_features import CLASS_NAMES, load_csv, window_features, windows


def main() -> None:
    args = sys.argv[1:]
    model_path = "xgboost_vibration_model.json"
    if "--model" in args:
        i = args.index("--model")
        model_path = args[i + 1]
        del args[i : i + 2]

    model = XGBClassifier()
    model.load_model(model_path)

    files: list[Path] = []
    for p in map(Path, args or ["."]):
        files += sorted(p.rglob("*.csv")) if p.is_dir() else [p]

    for f in files:
        if f.name.endswith("_fft_spectrum.csv"):
            continue
        data, rate, true_label = load_csv(str(f))
        X = np.array([window_features(w, rate) for w in windows(data)])
        if len(X) == 0:
            print(f"{f.name}: too short")
            continue
        p_abn = model.predict_proba(X)[:, 1]
        frac = float((p_abn >= 0.5).mean())
        verdict = CLASS_NAMES[int(frac >= 0.5)]
        print(f"{f.name}: {verdict.upper()}  abnormal windows={frac:.0%} "
              f"mean p={p_abn.mean():.2f} ({len(X)} windows, {rate:.0f} Hz)"
              + (f"  [file label: {true_label}]" if true_label else ""))


if __name__ == "__main__":
    main()
