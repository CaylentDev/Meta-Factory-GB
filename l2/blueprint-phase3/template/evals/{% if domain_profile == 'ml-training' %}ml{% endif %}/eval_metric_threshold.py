"""Eval: model validation accuracy and F1 meet minimum thresholds (>= 0.85)."""
from __future__ import annotations


def evaluate(run_info: dict, prev_metrics: dict) -> dict:
    acc = float(run_info["val_accuracy"])
    f1 = float(run_info["val_f1"])
    passed = acc >= 0.85 and f1 >= 0.85
    return {"id": "ml-metric-threshold", "passed": passed, "val_accuracy": acc, "val_f1": f1, "min_threshold": 0.85}
