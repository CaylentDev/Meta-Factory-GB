"""Eval: offline latest vs online snapshot skew within tolerance (<= 0.01)."""
from __future__ import annotations

import duckdb


def evaluate(db_path: str, run_info: dict) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    rows = con.execute("""
        WITH offline_latest AS (
            SELECT customer_id, tx_count_30d, avg_spend_30d,
                   ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY feature_ts DESC) AS rn
            FROM feature_history
        )
        SELECT o.customer_id,
               ABS(o.tx_count_30d - n.tx_count_30d) AS tx_diff,
               ABS(o.avg_spend_30d - n.avg_spend_30d) AS spend_diff
        FROM offline_latest o
        JOIN online_feature_snapshot n ON o.customer_id = n.customer_id
        WHERE o.rn = 1
    """).fetchall()
    con.close()
    max_skew = max((max(float(r[1]), float(r[2])) for r in rows), default=999.0)
    return {"id": "feature-offline-online-skew", "passed": len(rows) > 0 and max_skew <= 0.01, "max_skew": max_skew}
