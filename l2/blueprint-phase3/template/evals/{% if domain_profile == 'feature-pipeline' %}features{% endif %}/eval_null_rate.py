"""Eval: null rate across feature columns within threshold (<= 0.05)."""
from __future__ import annotations

import duckdb


def evaluate(db_path: str, run_info: dict) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    total, nulls = con.execute("""
        SELECT COUNT(*),
               SUM(CASE WHEN tx_count_30d IS NULL OR avg_spend_30d IS NULL THEN 1 ELSE 0 END)
        FROM offline_training_features
    """).fetchone()
    con.close()
    rate = (float(nulls or 0) / float(total)) if total else 1.0
    return {"id": "feature-null-rate", "passed": total > 0 and rate <= 0.05, "null_rate": round(rate, 4)}
