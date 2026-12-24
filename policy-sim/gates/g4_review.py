"""Gate G4: Deterministic static/policy checks + rubric-constrained agent review (blockers cannot be downgraded)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from gates.g2_build import scan_secrets
from hooks.lock_guard import verify_lock
from hooks.protected_path_guard import evaluate_paths

ROOT = Path(__file__).resolve().parents[2]
RUBRIC_PATH = ROOT / "policy-sim" / "review" / "rubric.yaml"


def run_g4(
    factory_root: Path,
    changed_paths: list[str],
    review_findings_path: Path,
    actor: str = "factory-builder[bot]",
    l2_infra_human_approved: bool = False,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    violations: list[str] = []

    # 1. Deterministic checks first (any finding here is an un-downgradable blocker)
    lock_res = verify_lock(factory_root)
    if not lock_res["passed"]:
        violations.extend(lock_res["violations"])

    path_res = evaluate_paths(
        actor=actor,
        changed_paths=changed_paths,
        lock_active=True,
        l2_infra_human_approved=l2_infra_human_approved,
        review_local_path=factory_root / "REVIEW.local.md",
        opa_bin=opa_bin,
    )
    if not path_res["passed"]:
        violations.extend(path_res["violations"])

    violations.extend(scan_secrets(factory_root))

    # 2. Structured rubric-constrained agent review
    rubric = yaml.safe_load(RUBRIC_PATH.read_text(encoding="utf-8"))
    sev_order: list[str] = rubric["severity_order"]
    sev_rank = {s: i for i, s in enumerate(sev_order)}
    rules: dict[str, Any] = rubric["rules"]

    review = json.loads(review_findings_path.read_text(encoding="utf-8"))
    if review.get("reviewer_identity") != "factory-reviewer[bot]":
        violations.append(f"G4-001: Review agent must be factory-reviewer[bot], got {review.get('reviewer_identity')}")

    open_blockers: list[str] = []
    for f in review.get("findings", []):
        rule_id = f.get("rule_id")
        sev = str(f.get("severity", "")).lower()
        status = str(f.get("status", "open")).lower()
        if rule_id not in rules:
            violations.append(f"G4-MALFORMED: unknown rubric rule_id '{rule_id}'")
            continue
        if sev not in sev_rank:
            violations.append(f"G4-MALFORMED: invalid severity '{sev}' for rule '{rule_id}'")
            continue
        min_sev = rules[rule_id]["min_severity"]
        if sev_rank[sev] < sev_rank[min_sev]:
            violations.append(
                f"G4-MALFORMED-DOWNGRADE: finding for rule '{rule_id}' labeled '{sev}' below rubric minimum '{min_sev}'"
            )
            continue
        if status == "open" and sev == "blocker":
            open_blockers.append(f"G4-BLOCKER[{rule_id}]: {f.get('message', '')}")

    violations.extend(open_blockers)

    return {
        "gate": "G4",
        "passed": len(violations) == 0,
        "violations": violations,
        "reviewer_identity": review.get("reviewer_identity"),
        "open_blockers": open_blockers,
    }
