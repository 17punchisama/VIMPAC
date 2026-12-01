# Models for the live prediction (read by the API from /app/models)

Files: `meta.json`, `xgboost.onnx`, `cnn1d.onnx`, produced by `prototype/train_all.py` (see docs/ml-training.md).

Current set: the OLD two-class model (normal/abnormal), kept until real data for all four classes has been
collected. Never copy a model trained on the synthetic data of `ml/tests/` here.
