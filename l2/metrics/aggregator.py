"""Fleet metrics aggregator computing all 7 v1.0 Section 7 success measures."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

INSUFFICIENT = "insufficient_data"


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def compute_fleet_metrics(artifacts: dict[str, Any]) -> dict[str, Any]:
    """Compute all 7 Section 7 success measures from deterministic fleet artifacts.

    Missing or empty inputs for any measure yield 'insufficient_data' (never 0).
    """
    changes = artifacts.get("changes") or []
    deployments = artifacts.get("prod_deployments") or []
    l2_upgrades = artifacts.get("l2_upgrades") or []
    rollbacks = artifacts.get("rollbacks") or []
    cost_records = artifacts.get("cost_records") or []

    # 1. Spec-to-staging lead time (hours)
    lead_hours = [
        (_parse_iso(c["staging_proven_at"]) - _parse_iso(c["spec_approved_at"])).total_seconds() / 3600.0
        for c in changes
        if c.get("spec_approved_at") and c.get("staging_proven_at")
    ]
    spec_to_staging = round(sum(lead_hours) / len(lead_hours), 4) if lead_hours else INSUFFICIENT

    # 2. Autonomous staging pass rate (share reaching staging without human repair)
    if changes:
        auto_ok = sum(1 for c in changes if c.get("reached_staging") and not c.get("human_repair_required"))
        auto_pass_rate: float | str = round(auto_ok / len(changes), 4)
    else:
        auto_pass_rate = INSUFFICIENT

    # 3. Human-gate no-rework approval rate (among staging-proven changes reviewed at human gate)
    reviewed = [c for c in changes if c.get("reached_staging") and c.get("human_gate_reviewed")]
    if reviewed:
        no_rework = sum(1 for c in reviewed if c.get("approved_without_rework"))
        human_no_rework_rate: float | str = round(no_rework / len(reviewed), 4)
    else:
        human_no_rework_rate = INSUFFICIENT

    # 4. Gate escape rate (defects found after staging / total prod deployments)
    if deployments:
        escapes = sum(1 for d in deployments if d.get("post_staging_defect"))
        gate_escape_rate: float | str = round(escapes / len(deployments), 4)
    else:
        gate_escape_rate = INSUFFICIENT

    # 5. L2 upgrade lead time (hours from blueprint release to child upgrade merged)
    upg_hours = [
        (_parse_iso(u["child_upgraded_at"]) - _parse_iso(u["l2_released_at"])).total_seconds() / 3600.0
        for u in l2_upgrades
        if u.get("l2_released_at") and u.get("child_upgraded_at")
    ]
    l2_upgrade_lead: float | str = round(sum(upg_hours) / len(upg_hours), 4) if upg_hours else INSUFFICIENT

    # 6. Rollback success rate
    if rollbacks:
        rb_ok = sum(1 for r in rollbacks if r.get("succeeded"))
        rollback_rate: float | str = round(rb_ok / len(rollbacks), 4)
    else:
        rollback_rate = INSUFFICIENT

    # 7. Cost per change (USD)
    costs = [float(r["total_usd"]) for r in cost_records if r.get("total_usd") is not None]
    cost_per_change: float | str = round(sum(costs) / len(costs), 4) if costs else INSUFFICIENT

    return {
        "schema": "metafactory/fleet-metrics/v1",
        "period": artifacts.get("period", "unknown"),
        "factories_observed": len({c.get("factory") for c in changes if c.get("factory")}),
        "measures": {
            "spec_to_staging_lead_time_hours": spec_to_staging,
            "autonomous_staging_pass_rate": auto_pass_rate,
            "human_gate_no_rework_approval_rate": human_no_rework_rate,
            "gate_escape_rate": gate_escape_rate,
            "l2_upgrade_lead_time_hours": l2_upgrade_lead,
            "rollback_success_rate": rollback_rate,
            "cost_per_change_usd": cost_per_change,
        },
        "counts": {
            "changes": len(changes),
            "prod_deployments": len(deployments),
            "l2_upgrades": len(l2_upgrades),
            "rollbacks": len(rollbacks),
            "cost_records": len(costs),
        },
    }


def compute_fleet_metrics_from_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"FAIL-CLOSED: fleet artifacts file missing: {path}")
    return compute_fleet_metrics(json.loads(path.read_text(encoding="utf-8")))
