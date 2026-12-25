"""Locked DQ eval authored by factory-test-author[bot]: row count within 20% of baseline."""
from __future__ import annotations

def evaluate(con, factory_root, log_text=""):
    rows = con.execute("SELECT COUNT(*) FROM claims_enriched").fetchone()[0]
    baseline = 100
    lo, hi = int(baseline * 0.8), int(baseline * 1.2)
    ok = lo <= rows <= hi
    return {"id": "dq_rowcount_band", "passed": ok, "rows": rows, "band": [lo, hi], "detail": f"rows={rows}, expected [{lo}, {hi}]"}
