"""Gate G1b: Independent Plan Reviewer agent (factory-reviewer[bot]) + deterministic pipeline hazard linter."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

REQUIRED_DIMENSIONS = (
    "idempotency",
    "partitioning",
    "backfill_safety",
    "failure_modes",
    "replay_behavior",
)


def _deterministic_hazard_lint(plan_text: str) -> list[str]:
    """Checklist-driven deterministic linter for known data-pipeline hazards (Section 8.2 note 2)."""
    hazards: list[str] = []
    lower = plan_text.lower()
    if "idempoten" not in lower and "overwrite" not in lower:
        hazards.append("HAZARD-001: plan does not mention idempotency or partition overwrite")
    if "partition" not in lower:
        hazards.append("HAZARD-002: plan does not specify partitioning strategy")
    if "backfill" not in lower:
        hazards.append("HAZARD-003: plan does not address backfill safety")
    if re.search(r"select\s+\*\s+from\s+prod", lower):
        hazards.append("HAZARD-004: plan references production data directly")
    return hazards


def run_g1b(
    plan_path: Path,
    reviewer_output_path: Path,
    risk_tier: str = "standard",
    human_plan_approved: bool = False,
) -> dict[str, Any]:
    violations: list[str] = []
    plan_text = plan_path.read_text(encoding="utf-8")

    # Section 4.1 & 3.3: elevated/regulated require human plan review
    if risk_tier in {"elevated", "regulated"} and not human_plan_approved:
        violations.append(f"G1B-000: risk_tier '{risk_tier}' requires human plan approval")

    violations.extend(_deterministic_hazard_lint(plan_text))

    review = json.loads(reviewer_output_path.read_text(encoding="utf-8"))
    if review.get("reviewer_identity") != "factory-reviewer[bot]":
        violations.append(f"G1B-001: Plan Reviewer must be factory-reviewer[bot], got {review.get('reviewer_identity')}")
    if review.get("session_id") == review.get("builder_session_id"):
        violations.append("G1B-002: Plan Reviewer must run in a separate session from Build agent")

    verdicts: dict[str, str] = review.get("verdicts", {})
    for dim in REQUIRED_DIMENSIONS:
        if verdicts.get(dim) != "pass":
            violations.append(f"G1B-003: plan review dimension '{dim}' did not pass (got '{verdicts.get(dim)}')")

    return {
        "gate": "G1b",
        "passed": len(violations) == 0,
        "violations": violations,
        "reviewer_identity": review.get("reviewer_identity"),
        "verdicts": verdicts,
    }
