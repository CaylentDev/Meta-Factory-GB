"""Synthetic tabular dataset & baseline metrics generator for ml-training profile."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any


def generate_fixtures(factory_root: Path) -> dict[str, Any]:
    fix_dir = factory_root / "fixtures"
    fix_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    rows = []
    for i in range(200):
        f1 = round(rng.uniform(-2.0, 2.0), 4)
        f2 = round(rng.uniform(-2.0, 2.0), 4)
        noise = rng.uniform(-0.25, 0.25)
        label = 1 if (1.2 * f1 - 0.9 * f2 + noise) > 0.0 else 0
        rows.append({"entity_id": f"ent-{i:04d}", "f1": f1, "f2": f2, "label": label})

    prev_metrics = {"model_version": "v1.0.0", "val_accuracy": 0.88, "val_f1": 0.87, "max_regression_tolerance": 0.02}
    (fix_dir / "training_data.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    (fix_dir / "previous_model_metrics.json").write_text(json.dumps(prev_metrics, indent=2) + "\n", encoding="utf-8")
    return {"dataset_rows": len(rows), "seed": 42}
