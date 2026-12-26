"""Synthetic fixture generator for feature-pipeline profile."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def generate_fixtures(factory_root: Path) -> dict[str, Any]:
    fix_dir = factory_root / "fixtures"
    fix_dir.mkdir(parents=True, exist_ok=True)

    # Historical feature values per customer_id (multiple timestamps, including AFTER label_ts)
    history = [
        {"customer_id": "c-001", "feature_ts": "2027-01-12T08:00:00Z", "tx_count_30d": 5, "avg_spend_30d": 40.0},
        {"customer_id": "c-001", "feature_ts": "2027-01-12T09:30:00Z", "tx_count_30d": 7, "avg_spend_30d": 52.0},
        {"customer_id": "c-001", "feature_ts": "2027-01-12T11:30:00Z", "tx_count_30d": 12, "avg_spend_30d": 95.0},
        {"customer_id": "c-002", "feature_ts": "2027-01-12T08:15:00Z", "tx_count_30d": 2, "avg_spend_30d": 18.0},
        {"customer_id": "c-002", "feature_ts": "2027-01-12T11:40:00Z", "tx_count_30d": 9, "avg_spend_30d": 74.0},
        {"customer_id": "c-003", "feature_ts": "2027-01-12T09:00:00Z", "tx_count_30d": 14, "avg_spend_30d": 110.0},
        {"customer_id": "c-003", "feature_ts": "2027-01-12T11:45:00Z", "tx_count_30d": 16, "avg_spend_30d": 115.0},
        {"customer_id": "c-004", "feature_ts": "2027-01-12T09:15:00Z", "tx_count_30d": 3, "avg_spend_30d": 22.5},
        {"customer_id": "c-004", "feature_ts": "2027-01-12T11:50:00Z", "tx_count_30d": 4, "avg_spend_30d": 26.0},
    ]

    # Entity labels taken at 10:00Z (so 11:30Z..11:50Z features are in the FUTURE!)
    labels = [
        {"customer_id": "c-001", "label_ts": "2027-01-12T10:00:00Z", "churn_label": 0},
        {"customer_id": "c-002", "label_ts": "2027-01-12T10:00:00Z", "churn_label": 1},
        {"customer_id": "c-003", "label_ts": "2027-01-12T10:00:00Z", "churn_label": 0},
        {"customer_id": "c-004", "label_ts": "2027-01-12T10:00:00Z", "churn_label": 1},
    ]

    (fix_dir / "feature_history.json").write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")
    (fix_dir / "entity_labels.json").write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
    return {"history_rows": len(history), "label_rows": len(labels)}
