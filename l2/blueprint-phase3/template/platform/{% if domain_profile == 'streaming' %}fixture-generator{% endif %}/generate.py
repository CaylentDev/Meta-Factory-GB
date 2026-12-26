"""Synthetic event stream fixture generator (broker stand-in) for streaming profile."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def generate_fixtures(factory_root: Path) -> dict[str, Any]:
    fix_dir = factory_root / "fixtures"
    fix_dir.mkdir(parents=True, exist_ok=True)
    events = [
        # Valid v1 events
        {"event_id": "evt-001", "schema_version": 1, "event_time": "2027-01-12T10:00:00Z", "user_hash": "u_8f2a", "amount_usd": 42.50, "event_type": "purchase", "note": "order ok"},
        {"event_id": "evt-002", "schema_version": 1, "event_time": "2027-01-12T10:01:00Z", "user_hash": "u_9c1b", "amount_usd": 19.99, "event_type": "purchase", "note": "contact alice@example.com"},
        {"event_id": "evt-003", "schema_version": 1, "event_time": "2027-01-12T10:02:00Z", "user_hash": "u_3d4e", "amount_usd": 120.00, "event_type": "refund", "note": "ref ssn 123-45-6789"},
        # Additive v2 schema evolution events (extra optional field 'channel' accepted)
        {"event_id": "evt-004", "schema_version": 2, "event_time": "2027-01-12T10:03:00Z", "user_hash": "u_7a1c", "amount_usd": 88.00, "event_type": "purchase", "note": "v2 ok", "channel": "mobile"},
        {"event_id": "evt-005", "schema_version": 2, "event_time": "2027-01-12T10:04:00Z", "user_hash": "u_2b5f", "amount_usd": 15.25, "event_type": "purchase", "note": "v2 web", "channel": "web"},
        # Breaking schema events (must route to DLQ)
        {"event_id": "evt-bad-1", "schema_version": 2, "event_time": "2027-01-12T10:04:10Z", "user_hash": "u_0001", "amount_usd": "NOT_A_NUMBER", "event_type": "purchase", "note": "type break"},
        {"event_id": "evt-bad-2", "schema_version": 2, "event_time": "2027-01-12T10:04:20Z", "user_hash": "u_0002", "amount_usd": 10.00, "note": "missing event_type"},
        # Late events (older than watermark 10:05:00Z minus 300s allowed lateness -> must route to DLQ)
        {"event_id": "evt-late-1", "schema_version": 1, "event_time": "2027-01-12T09:40:00Z", "user_hash": "u_5e6f", "amount_usd": 50.00, "event_type": "purchase", "note": "arrived late"},
        {"event_id": "evt-late-2", "schema_version": 1, "event_time": "2027-01-12T09:50:00Z", "user_hash": "u_6f7a", "amount_usd": 31.00, "event_type": "refund", "note": "arrived late 2"},
        # Current watermark advancing event
        {"event_id": "evt-006", "schema_version": 2, "event_time": "2027-01-12T10:05:00Z", "user_hash": "u_4c8d", "amount_usd": 64.00, "event_type": "purchase", "note": "on time", "channel": "api"},
    ]
    out_path = fix_dir / "events.jsonl"
    out_path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    return {"events_path": str(out_path), "total_events": len(events)}
