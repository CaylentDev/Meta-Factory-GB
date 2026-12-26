"""Eval: no metric regression beyond tolerance vs previous champion model."""
from __future__ import annotations


def evaluate(run_info: dict, prev_metrics: dict) -> dict:
    tol = float(prev_metrics.get("max_regression_tolerance", 0.02))
    acc_ok = float(run_info["val_accuracy"]) >= float(prev_metrics["val_accuracy"]) - tol
    f1_ok = float(run_info["val_f1"]) >= float(prev_metrics["val_f1"]) - tol
    return {
        "id": "ml-regression-guard",
        "passed": acc_ok and f1_ok,
        "val_accuracy": run_info["val_accuracy"],
        "prev_accuracy": prev_metrics["val_accuracy"],
        "val_f1": run_info["val_f1"],
        "prev_f1": prev_metrics["val_f1"],
        "tolerance": tol,
    }
