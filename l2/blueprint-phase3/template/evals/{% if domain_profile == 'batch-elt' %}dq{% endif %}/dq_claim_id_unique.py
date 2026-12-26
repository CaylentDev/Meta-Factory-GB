"""Locked DQ eval authored by factory-test-author[bot]: claim_id uniqueness."""
from __future__ import annotations

def evaluate(con, factory_root, log_text=""):
    dups = con.execute(
        "SELECT COUNT(*) FROM (SELECT claim_id FROM claims_enriched GROUP BY claim_id HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    return {"id": "dq_claim_id_unique", "passed": dups == 0, "failures": dups, "detail": f"duplicate claim_ids={dups}"}
