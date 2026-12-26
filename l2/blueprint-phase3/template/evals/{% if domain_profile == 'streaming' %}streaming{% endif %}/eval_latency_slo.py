"""Eval: p95 processing latency within SLO (<= 50 ms)."""
from __future__ import annotations


def evaluate(db_path: str, dlq_records: list[dict], run_info: dict, log_text: str) -> dict:
    p95 = float(run_info["p95_latency_ms"])
    slo_ms = 50.0
    return {"id": "stream-latency-slo", "passed": p95 <= slo_ms, "p95_latency_ms": p95, "slo_ms": slo_ms}
