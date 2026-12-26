"""Locked DQ eval authored by factory-test-author[bot]: provider_id referential integrity."""
from __future__ import annotations

def evaluate(con, factory_root, log_text=""):
    orphans = con.execute(
        "SELECT COUNT(*) FROM claims_enriched c LEFT JOIN stg_providers p ON c.provider_id = p.provider_id WHERE p.provider_id IS NULL"
    ).fetchone()[0]
    return {"id": "dq_provider_referential", "passed": orphans == 0, "failures": orphans, "detail": f"orphan providers={orphans}"}
