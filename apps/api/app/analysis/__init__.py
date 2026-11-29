"""Signal analysis: windowing, spectrum, features (contracts/features.md), acquisition quality."""

from app.analysis.features import (
    FeatureParams,
    FeatureVector,
    IncompleteWindowError,
    extract_features,
    feature_order,
)
from app.analysis.preprocess import PreprocessParams, prepare_accel, preprocess, to_dynamic
from app.analysis.quality import QualityTracker, estimate_rate
from app.analysis.windowing import Window, Windower, WindowSpec

__all__ = [
    "FeatureParams",
    "FeatureVector",
    "IncompleteWindowError",
    "PreprocessParams",
    "QualityTracker",
    "Window",
    "WindowSpec",
    "Windower",
    "estimate_rate",
    "extract_features",
    "feature_order",
    "prepare_accel",
    "preprocess",
    "to_dynamic",
]
