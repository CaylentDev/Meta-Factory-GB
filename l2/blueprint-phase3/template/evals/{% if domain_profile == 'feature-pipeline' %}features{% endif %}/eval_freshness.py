"""Eval: online feature snapshot freshness within SLO (<= 60 minutes from reference clock)."""
from __future__ import annotations

import duckdb


def evaluate(db_path: str, run_info: dict) -> dict:
    ref_now = run_info["reference_now_iso"]
    con = duckdb.connect(db_path, read_only=True)
    max_lag = con.execute(
        f"SELECT MAX(DATE_DIFF('minute', feature_ts, TIMESTAMP '{ref_now}')) FROM online_feature_snapshot"
    ).fetchone()[0]
    con.close()
    lag = float(max_lag) if max_lag is not None else 9999.0
    return {"id": "feature-freshness-slo", "passed": lag <= 60.0, "max_lag_minutes": lag, "slo_minutes": 60.0}
