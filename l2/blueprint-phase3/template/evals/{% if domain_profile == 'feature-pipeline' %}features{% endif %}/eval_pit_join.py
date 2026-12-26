"""Eval: point-in-time join correctness (no future feature values in offline_training_features)."""
from __future__ import annotations

import duckdb


def evaluate(db_path: str, run_info: dict) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    leaks = con.execute(
        "SELECT customer_id, feature_ts, label_ts FROM offline_training_features WHERE feature_ts > label_ts"
    ).fetchall()
    total = con.execute("SELECT COUNT(*) FROM offline_training_features").fetchone()[0]
    con.close()
    return {
        "id": "feature-pit-join",
        "passed": total > 0 and len(leaks) == 0,
        "rows_checked": total,
        "future_leaks": [r[0] for r in leaks],
    }
