"""Eval: watermark / late-event handling prevents late events from entering output table."""
from __future__ import annotations

from datetime import datetime, timezone
import duckdb


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def evaluate(db_path: str, dlq_records: list[dict], run_info: dict, log_text: str) -> dict:
    wm = _ts(run_info["watermark_iso"])
    lateness = float(run_info["allowed_lateness_sec"])
    con = duckdb.connect(db_path, read_only=True)
    rows = con.execute("SELECT event_id, event_time FROM stream_events_out").fetchall()
    con.close()
    late_leaks = [r[0] for r in rows if (wm - _ts(r[1])).total_seconds() > lateness]
    return {"id": "stream-late-events", "passed": len(late_leaks) == 0, "late_leaks": late_leaks}
