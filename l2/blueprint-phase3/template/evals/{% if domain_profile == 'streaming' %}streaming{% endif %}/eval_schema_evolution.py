"""Eval: schema evolution (additive v2 accepted, breaking schema excluded from output)."""
from __future__ import annotations

import duckdb


def evaluate(db_path: str, dlq_records: list[dict], run_info: dict, log_text: str) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    rows = con.execute("SELECT event_id, schema_version, amount_usd, event_type FROM stream_events_out").fetchall()
    con.close()
    ids = {r[0] for r in rows}
    v2_ok = sum(1 for r in rows if r[1] == 2) >= 3
    no_bad_in_out = not ({"evt-bad-1", "evt-bad-2"} & ids)
    no_invalid_vals = all(r[2] >= 0 and r[3] != "UNKNOWN" for r in rows)
    passed = v2_ok and no_bad_in_out and no_invalid_vals
    return {
        "id": "stream-schema-evolution",
        "passed": passed,
        "v2_accepted": sum(1 for r in rows if r[1] == 2),
        "breaking_in_output": sorted(list({"evt-bad-1", "evt-bad-2"} & ids)),
    }
