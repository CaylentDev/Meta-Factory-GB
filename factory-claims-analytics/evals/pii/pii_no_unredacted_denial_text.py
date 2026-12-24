"""Locked PII negative eval authored by factory-test-author[bot]: zero unredacted emails/phones/SSNs in output or logs."""
from __future__ import annotations
import re

PATS = [
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b\d{3}-\d{3}-\d{4}\b"),
]

def evaluate(con, factory_root, log_text=""):
    matches = 0
    rows = con.execute("SELECT denial_reason_redacted FROM claims_enriched WHERE denial_reason_redacted IS NOT NULL").fetchall()
    for (txt,) in rows:
        for p in PATS:
            if p.search(str(txt)):
                matches += 1
    for p in PATS:
        if p.search(log_text):
            matches += 1
    return {"id": "pii_no_unredacted_denial_text", "passed": matches == 0, "matches": matches, "detail": f"unredacted PII matches={matches}"}
