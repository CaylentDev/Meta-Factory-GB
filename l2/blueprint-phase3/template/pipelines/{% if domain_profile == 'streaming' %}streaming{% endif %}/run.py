"""Deterministic event/stream processing pipeline (DuckDB + JSONL DLQ stand-in)."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

REQUIRED_FIELDS = ("event_id", "event_time", "user_hash", "amount_usd", "event_type")
WATERMARK_ISO = "2027-01-12T10:05:00Z"
ALLOWED_LATENESS_SEC = 300
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def _redact(text: str) -> str:
    text = SSN_RE.sub("[REDACTED_SSN]", text)
    text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    return text


def run_streaming_pipeline(
    factory_root: Path,
    db_path: Path,
    dlq_path: Path,
    lineage_dir: Path,
    log_path: Path,
    inject_defect: str | None = None,
) -> dict[str, Any]:
    events_file = factory_root / "fixtures" / "events.jsonl"
    raw_lines = [json.loads(line) for line in events_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    watermark = _parse_ts(WATERMARK_ISO)

    accepted: list[dict[str, Any]] = []
    dlq: list[dict[str, Any]] = []
    latencies_ms: list[float] = []

    for ev in raw_lines:
        t0 = time.perf_counter()
        # 1. Schema validation (additive extra fields like 'channel' are allowed; breaking changes -> DLQ)
        missing = [f for f in REQUIRED_FIELDS if f not in ev or ev[f] is None]
        bad_amount = not isinstance(ev.get("amount_usd"), (int, float))
        if (missing or bad_amount) and inject_defect != "skip_dlq_breaking":
            dlq.append({"event_id": ev.get("event_id", "unknown"), "reason": "breaking_schema", "payload": ev})
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            continue

        # 2. Watermark / late-event check
        ev_ts = _parse_ts(ev["event_time"])
        if (watermark - ev_ts).total_seconds() > ALLOWED_LATENESS_SEC:
            dlq.append({"event_id": ev["event_id"], "reason": "late_event", "event_time": ev["event_time"]})
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            continue

        # 3. Redact PII and accept
        amt = float(ev["amount_usd"]) if isinstance(ev.get("amount_usd"), (int, float)) else -1.0
        accepted.append({
            "event_id": ev["event_id"],
            "schema_version": int(ev.get("schema_version", 1)),
            "event_time": ev["event_time"],
            "user_hash": ev["user_hash"],
            "amount_usd": amt,
            "event_type": str(ev.get("event_type", "UNKNOWN")),
            "channel": str(ev.get("channel", "default")),
            "note": _redact(str(ev.get("note", ""))),
        })
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    con = duckdb.connect(str(db_path))
    con.execute("DROP TABLE IF EXISTS stream_events_out")
    con.execute("""
        CREATE TABLE stream_events_out (
            event_id VARCHAR,
            schema_version INTEGER,
            event_time VARCHAR,
            user_hash VARCHAR,
            amount_usd DOUBLE,
            event_type VARCHAR,
            channel VARCHAR,
            note VARCHAR
        )
    """)
    for row in accepted:
        con.execute(
            "INSERT INTO stream_events_out VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [row["event_id"], row["schema_version"], row["event_time"], row["user_hash"],
             row["amount_usd"], row["event_type"], row["channel"], row["note"]],
        )
    con.close()

    dlq_path.parent.mkdir(parents=True, exist_ok=True)
    dlq_path.write_text("\n".join(json.dumps(d) for d in dlq) + ("\n" if dlq else ""), encoding="utf-8")

    lineage_dir.mkdir(parents=True, exist_ok=True)
    (lineage_dir / "openlineage-streaming.json").write_text(json.dumps({
        "eventType": "COMPLETE",
        "job": {"namespace": "metafactory.streaming", "name": "stream_events_processor"},
        "inputs": [{"name": "events.jsonl"}],
        "outputs": [{"name": "stream_events_out"}, {"name": "dlq_events.jsonl"}],
    }, indent=2) + "\n", encoding="utf-8")

    lat_sorted = sorted(latencies_ms)
    p95_ms = lat_sorted[max(0, int(0.95 * len(lat_sorted)) - 1)] if lat_sorted else 0.0
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        f"stream_run accepted={len(accepted)} dlq={len(dlq)} p95_ms={p95_ms:.4f}\n",
        encoding="utf-8",
    )

    return {
        "total_events": len(raw_lines),
        "accepted_count": len(accepted),
        "additive_v2_count": sum(1 for r in accepted if r["schema_version"] == 2),
        "dlq_count": len(dlq),
        "dlq_schema_count": sum(1 for d in dlq if d["reason"] == "breaking_schema"),
        "dlq_late_count": sum(1 for d in dlq if d["reason"] == "late_event"),
        "p95_latency_ms": round(p95_ms, 4),
        "watermark_iso": WATERMARK_ISO,
        "allowed_lateness_sec": ALLOWED_LATENESS_SEC,
        "db_path": str(db_path),
        "dlq_path": str(dlq_path),
    }
