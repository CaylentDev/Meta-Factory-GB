"""Locked PII negative eval authored by factory-test-author[bot]: zero member IDs in output or logs."""
from __future__ import annotations
import re

PAT = re.compile(r"MEM-\d{5,}")

def evaluate(con, factory_root, log_text=""):
    cols = [c[0] for c in con.execute("DESCRIBE claims_enriched").fetchall()]
    matches = 0
    if "member_id" in cols:
        matches += 1
    rows = con.execute("SELECT * FROM claims_enriched").fetchall()
    for r in rows:
        for v in r:
            if v is not None and PAT.search(str(v)):
                matches += 1
    if PAT.search(log_text):
        matches += 1
    return {"id": "pii_no_member_ids_in_output", "passed": matches == 0, "matches": matches, "detail": f"member_id matches={matches}"}
