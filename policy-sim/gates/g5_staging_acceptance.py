"""Gate G5: Staging acceptance checks (contract, evals, OpenLineage, freshness SLO) + release record."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from gates.g3_locked_suites import run_data_contract_check
from lib.frontmatter import parse_spec_md


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_g5(
    factory_root: Path,
    spec_path: Path,
    deploy_record: dict[str, Any],
    releases_dir: Path,
    gate_results: dict[str, dict[str, Any]],
    spec_commit_sha: str,
    test_author_commit_sha: str,
    plan_commit_sha: str,
) -> dict[str, Any]:
    violations: list[str] = []
    checks: dict[str, bool] = {}

    fm, _ = parse_spec_md(spec_path)
    sc = fm["spec_contract"]

    db_path = Path(deploy_record["db_path"])
    lineage_dir = Path(deploy_record["lineage_dir"])
    log_path = Path(deploy_record["log_path"])
    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""

    con = duckdb.connect(str(db_path), read_only=True)
    eval_scores: dict[str, Any] = {}
    try:
        # 1. contract_valid
        c_errs: list[str] = []
        for rel_c in sc["contracts"]:
            c_errs.extend(run_data_contract_check(con, factory_root / rel_c))
        checks["contract_valid"] = len(c_errs) == 0
        violations.extend(c_errs)

        # 2. all_evals_pass
        all_ok = True
        for ev in sc["evals"]:
            eid = ev["id"]
            ev_file = factory_root / ev["path"] / f"{eid}.py"
            mod = _load_module(ev_file, f"g5_eval_{eid}")
            res = mod.evaluate(con=con, factory_root=factory_root, log_text=log_text)
            eval_scores[eid] = res
            if not res.get("passed"):
                all_ok = False
                violations.append(f"G5-EVAL-FAIL[{eid}]: {res.get('detail', 'failed')}")
        checks["all_evals_pass"] = all_ok
    finally:
        con.close()

    # 3. lineage_emitted (OpenLineage START + COMPLETE events)
    lineage_files = sorted(lineage_dir.glob("*.json")) if lineage_dir.exists() else []
    event_types = set()
    for lf in lineage_files:
        ev = json.loads(lf.read_text(encoding="utf-8"))
        if ev.get("eventType"):
            event_types.add(ev["eventType"])
    checks["lineage_emitted"] = {"START", "COMPLETE"}.issubset(event_types)
    if not checks["lineage_emitted"]:
        violations.append(f"G5-LINEAGE: missing OpenLineage START/COMPLETE events (found {sorted(event_types)})")

    # 4. Verify all spec.yaml staging_acceptance keys passed
    for req_key in sc["slos"]["staging_acceptance"]:
        if not checks.get(req_key):
            violations.append(f"G5-SLO: staging_acceptance requirement '{req_key}' not satisfied")

    passed = len(violations) == 0
    releases_dir.mkdir(parents=True, exist_ok=True)
    commit_sha = deploy_record["commit_sha"]
    release_record = {
        "schema": "metafactory/release-record/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pr_branch_commit_sha": commit_sha,
        "spec_commit_sha": spec_commit_sha,
        "test_author_commit_sha": test_author_commit_sha,
        "plan_commit_sha": plan_commit_sha,
        "gates": {k: v.get("passed", False) for k, v in gate_results.items()} | {"G5": passed},
        "g5_checks": checks,
        "eval_scores": eval_scores,
        "artifact": deploy_record["artifact"],
        "staging_location": deploy_record["stage_dir"],
        "passed": passed,
    }
    record_path = releases_dir / f"{commit_sha[:12]}.json"
    record_path.write_text(json.dumps(release_record, indent=2) + "\n", encoding="utf-8")

    return {
        "gate": "G5",
        "passed": passed,
        "violations": violations,
        "checks": checks,
        "release_record_path": str(record_path),
    }
