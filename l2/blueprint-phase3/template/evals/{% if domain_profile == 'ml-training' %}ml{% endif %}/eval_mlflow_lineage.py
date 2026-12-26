"""Eval: MLflow-compatible run metadata includes params, metrics, artifact SHA-256, and dataset lineage."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def evaluate(run_info: dict, prev_metrics: dict) -> dict:
    meta = json.loads(Path(run_info["mlflow_run_path"]).read_text(encoding="utf-8"))
    model_sha_actual = hashlib.sha256(Path(run_info["model_path"]).read_bytes()).hexdigest()
    art_sha = (meta.get("artifacts") or [{}])[0].get("sha256")
    has_fields = (
        bool(meta.get("run_id"))
        and "seed" in (meta.get("params") or {})
        and "val_accuracy" in (meta.get("metrics") or {})
        and bool((meta.get("lineage") or {}).get("dataset_sha256"))
        and art_sha == model_sha_actual
    )
    return {"id": "ml-lineage-metadata", "passed": has_fields, "run_id": meta.get("run_id"), "artifact_sha_matches": art_sha == model_sha_actual}
