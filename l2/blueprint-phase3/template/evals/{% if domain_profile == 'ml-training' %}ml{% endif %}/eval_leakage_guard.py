"""Eval: train/val entity-overlap and target-column leakage guard."""
from __future__ import annotations

import json
from pathlib import Path


def evaluate(run_info: dict, prev_metrics: dict) -> dict:
    split = json.loads(Path(run_info["split_manifest_path"]).read_text(encoding="utf-8"))
    overlap = sorted(set(split["train_entity_ids"]) & set(split["val_entity_ids"]))
    target_in_features = "label" in split["features_used"]
    passed = len(overlap) == 0 and not target_in_features
    return {
        "id": "ml-leakage-guard",
        "passed": passed,
        "entity_overlap_count": len(overlap),
        "target_in_features": target_in_features,
    }
