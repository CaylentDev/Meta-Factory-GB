"""Gate G1a: Deterministic plan scope, protected-path check, spec SHA reference, and eval traceability."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from hooks.protected_path_guard import evaluate_paths
from lib.frontmatter import parse_spec_md


def _parse_plan_frontmatter(plan_path: Path) -> dict[str, Any]:
    text = plan_path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError("plan.md missing YAML frontmatter")
    parts = text.split("\n---\n", 1)
    return yaml.safe_load(parts[0][4:])


def run_g1a(
    factory_root: Path,
    spec_path: Path,
    plan_path: Path,
    approved_spec_sha: str,
    actor: str = "factory-builder[bot]",
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    violations: list[str] = []
    fm, _ = parse_spec_md(spec_path)
    sc = fm["spec_contract"]
    plan_meta = _parse_plan_frontmatter(plan_path)

    if plan_meta.get("spec_commit_sha") != approved_spec_sha:
        violations.append(
            f"G1A-001: plan spec_commit_sha '{plan_meta.get('spec_commit_sha')}' != approved '{approved_spec_sha}'"
        )

    planned_paths: list[str] = [p.removeprefix("./").lstrip("/") for p in plan_meta.get("planned_paths", [])]
    allowed_paths: list[str] = [p.removeprefix("./").lstrip("/") for p in sc.get("allowed_paths", [])]

    for p in planned_paths:
        if not any(p.startswith(ap) for ap in allowed_paths):
            violations.append(f"G1A-002: planned path '{p}' is outside spec allowed_paths {allowed_paths}")

    path_check = evaluate_paths(actor=actor, changed_paths=planned_paths, lock_active=True, opa_bin=opa_bin)
    violations.extend(path_check["violations"])

    # Every acceptance eval ID in spec.yaml must map to a locked test file on disk
    eval_map: dict[str, str] = plan_meta.get("eval_mapping", {})
    for ev in sc.get("evals", []):
        eid = ev["id"]
        mapped = eval_map.get(eid)
        if not mapped:
            violations.append(f"G1A-003: spec eval '{eid}' not mapped in plan.md")
        elif not (factory_root / mapped).exists():
            violations.append(f"G1A-004: mapped locked test '{mapped}' for eval '{eid}' does not exist")

    return {
        "gate": "G1a",
        "passed": len(violations) == 0,
        "violations": violations,
        "planned_paths": planned_paths,
    }
