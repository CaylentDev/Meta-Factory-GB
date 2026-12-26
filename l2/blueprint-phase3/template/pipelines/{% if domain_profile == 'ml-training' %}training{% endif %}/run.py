"""Reproducible model training pipeline with MLflow-compatible run metadata."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def run_training_pipeline(
    factory_root: Path,
    out_dir: Path,
    lineage_dir: Path,
    log_path: Path,
    seed: int = 42,
    inject_defect: str | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    data_path = factory_root / "fixtures" / "training_data.json"
    raw_bytes = data_path.read_bytes()
    dataset_sha = hashlib.sha256(raw_bytes).hexdigest()
    rows = json.loads(raw_bytes.decode("utf-8"))

    # Deterministic entity-disjoint 80/20 split
    train_rows = rows[:160]
    val_rows = rows[160:]
    features_used = ["f1", "f2"]

    if inject_defect == "train_val_leakage":
        # Deliberate defect: leak 10 validation entities into training set and include target column
        train_rows = train_rows + val_rows[:10]
        features_used = ["f1", "f2", "label"]

    # Deterministic pure-Python logistic regression via batch gradient descent
    w1, w2, b = 0.0, 0.0, 0.0
    lr = 0.25
    epochs = 200
    n = float(len(train_rows))
    for _ in range(epochs):
        g1 = g2 = gb = 0.0
        for r in train_rows:
            pred = _sigmoid(w1 * r["f1"] + w2 * r["f2"] + b)
            err = pred - r["label"]
            g1 += err * r["f1"]
            g2 += err * r["f2"]
            gb += err
        w1 -= lr * (g1 / n)
        w2 -= lr * (g2 / n)
        b -= lr * (gb / n)

    tp = fp = tn = fn = 0
    for r in val_rows:
        p = 1 if _sigmoid(w1 * r["f1"] + w2 * r["f2"] + b) >= 0.5 else 0
        y = r["label"]
        if p == 1 and y == 1:
            tp += 1
        elif p == 1 and y == 0:
            fp += 1
        elif p == 0 and y == 0:
            tn += 1
        else:
            fn += 1

    val_acc = (tp + tn) / max(1, len(val_rows))
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    val_f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0

    model_artifact = {
        "schema": "metafactory/model-artifact/v1",
        "algorithm": "logistic_regression_gd",
        "seed": seed,
        "features": features_used,
        "weights": {"f1": round(w1, 6), "f2": round(w2, 6), "bias": round(b, 6)},
    }
    model_path = out_dir / "model.json"
    model_bytes = (json.dumps(model_artifact, indent=2, sort_keys=True) + "\n").encode("utf-8")
    model_path.write_bytes(model_bytes)
    model_sha = hashlib.sha256(model_bytes).hexdigest()

    split_manifest = {
        "train_entity_ids": [r["entity_id"] for r in train_rows],
        "val_entity_ids": [r["entity_id"] for r in val_rows],
        "features_used": features_used,
    }
    split_path = out_dir / "split_manifest.json"
    split_path.write_text(json.dumps(split_manifest, indent=2) + "\n", encoding="utf-8")

    run_id = hashlib.sha256(f"{dataset_sha}:{seed}:{model_sha}".encode("utf-8")).hexdigest()[:16]
    mlflow_meta = {
        "schema": "mlflow/run-metadata/v1",
        "run_id": f"run-{run_id}",
        "experiment_name": "risk-model-training",
        "status": "FINISHED",
        "params": {"seed": seed, "epochs": epochs, "learning_rate": lr, "algorithm": "logistic_regression_gd"},
        "metrics": {"val_accuracy": round(val_acc, 4), "val_f1": round(val_f1, 4)},
        "artifacts": [{"path": "model.json", "sha256": model_sha, "bytes": len(model_bytes)}],
        "lineage": {
            "dataset_path": "fixtures/training_data.json",
            "dataset_sha256": dataset_sha,
            "train_rows": len(train_rows),
            "val_rows": len(val_rows),
        },
    }
    mlflow_path = out_dir / "mlflow_run.json"
    mlflow_path.write_text(json.dumps(mlflow_meta, indent=2) + "\n", encoding="utf-8")

    lineage_dir.mkdir(parents=True, exist_ok=True)
    (lineage_dir / "openlineage-training.json").write_text(json.dumps({
        "eventType": "COMPLETE",
        "job": {"namespace": "metafactory.ml", "name": "risk_model_trainer"},
        "inputs": [{"name": "training_data.json", "sha256": dataset_sha}],
        "outputs": [{"name": "model.json", "sha256": model_sha}],
    }, indent=2) + "\n", encoding="utf-8")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(f"ml_run run_id={mlflow_meta['run_id']} val_acc={val_acc:.4f} val_f1={val_f1:.4f}\n", encoding="utf-8")

    return {
        "run_id": mlflow_meta["run_id"],
        "val_accuracy": round(val_acc, 4),
        "val_f1": round(val_f1, 4),
        "model_path": str(model_path),
        "model_sha256": model_sha,
        "split_manifest_path": str(split_path),
        "mlflow_run_path": str(mlflow_path),
    }
