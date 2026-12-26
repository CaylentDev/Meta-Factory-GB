"""Eval: dead-letter queue routing captures all breaking schema and late events."""
from __future__ import annotations


def evaluate(db_path: str, dlq_records: list[dict], run_info: dict, log_text: str) -> dict:
    by_id = {d["event_id"]: d["reason"] for d in dlq_records}
    expected = {
        "evt-bad-1": "breaking_schema",
        "evt-bad-2": "breaking_schema",
        "evt-late-1": "late_event",
        "evt-late-2": "late_event",
    }
    missing = [k for k, v in expected.items() if by_id.get(k) != v]
    return {"id": "stream-dlq-routing", "passed": len(missing) == 0, "missing_from_dlq": missing, "dlq_count": len(dlq_records)}
