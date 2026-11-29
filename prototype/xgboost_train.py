"""Train XGBoost on labelled vibration CSVs.

Usage: python xgboost_train.py <csv_dir_or_file> [...]
Each file is split in time (first 80% train, last 20% test, with a gap of one
window) so overlapping windows never leak across the split.
"""
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.metrics import classification_report, confusion_matrix
from xgboost import XGBClassifier

from vib_features import CLASS_NAMES, LABEL_MAP, STEP_SIZE, WINDOW_SIZE, load_csv, window_features, windows


def collect(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        files += sorted(p.rglob("*.csv")) if p.is_dir() else [p]
    return [f for f in files if not f.name.endswith("_fft_spectrum.csv")]


def build(data: np.ndarray, rate: float, label: int):
    return [window_features(w, rate) for w in windows(data)], [label] * len(list(windows(data)))


def main() -> None:
    files = collect(sys.argv[1:] or ["."])
    Xtr, ytr, Xte, yte, rates = [], [], [], [], []
    for f in files:
        data, rate, label = load_csv(str(f))
        if label not in LABEL_MAP:
            print(f"skip {f} (unknown label {label!r})")
            continue
        y = LABEL_MAP[label]
        cut = int(len(data) * 0.8)
        for part, X, Y in ((data[:cut], Xtr, ytr), (data[cut + WINDOW_SIZE :], Xte, yte)):
            for w in windows(part):
                X.append(window_features(w, rate))
                Y.append(y)
        rates.append(rate)
        print(f"{f}: label={label} rate={rate:.1f} Hz")

    Xtr, ytr, Xte, yte = map(np.array, (Xtr, ytr, Xte, yte))
    if len(set(ytr)) < 2:
        sys.exit("need at least two classes in training data")

    model = XGBClassifier(n_estimators=100, max_depth=4, learning_rate=0.05, random_state=42)
    model.fit(Xtr, ytr)

    pred = model.predict(Xte)
    print("\n--- hold-out (last 20% of each file) ---")
    print(confusion_matrix(yte, pred))
    print(classification_report(yte, pred, labels=[0, 1], target_names=CLASS_NAMES, zero_division=0))

    model.save_model("xgboost_vibration_model.json")
    Path("xgboost_vibration_model.meta.json").write_text(
        json.dumps({"window": WINDOW_SIZE, "step": STEP_SIZE, "train_rates_hz": rates, "classes": CLASS_NAMES})
    )
    print("saved xgboost_vibration_model.json")


if __name__ == "__main__":
    main()
