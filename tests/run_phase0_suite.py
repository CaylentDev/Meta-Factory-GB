"""Phase 0 Golden Child Factory verification suite: executes P1-P6 and N1-N13 and emits verify-report.json."""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
POLICY_SIM = ROOT / "policy-sim"
if str(POLICY_SIM) not in sys.path:
    sys.path.insert(0, str(POLICY_SIM))

from gates.g0_spec_approval import run_g0
from gates.g1a_plan_scope import run_g1a
from gates.g1b_plan_review import run_g1b
from gates.g2_build import run_g2
from gates.g3_locked_suites import run_g3
from gates.g4_review import run_g4
from gates.g5_staging_acceptance import run_g5
from gates.human_gate_merge import run_human_merge_gate
from gates.human_gate_prod import authorize_and_promote_prod, rollback_prod_snapshot
from gates.maintain_bands import evaluate_bands
from gates.staging_deploy import deploy_to_staging
from hooks.lock_guard import check_write_hook, verify_lock, write_lock
from hooks.protected_path_guard import evaluate_paths
from lib.frontmatter import validate_verify_report
from lib.identity import BUILDER_BOT, DEPLOYER_BOT, TEST_AUTHOR_BOT
from lib.opa_client import OpaUnavailableError, opa_eval, opa_version


def _git(repo: Path, *args: str) -> str:
    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "Meta-Factory Local")
    env.setdefault("GIT_AUTHOR_EMAIL", "factory@breakthruventures.ai")
    env.setdefault("GIT_COMMITTER_NAME", "Meta-Factory Local")
    env.setdefault("GIT_COMMITTER_EMAIL", "factory@breakthruventures.ai")
    proc = subprocess.run(["git", *args], cwd=str(repo), env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _write_evidence(ev_dir: Path, test_id: str, name: str, payload: Any) -> str:
    d = ev_dir / test_id
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    return p.relative_to(ROOT).as_posix()


def _init_sandbox_factory(work_dir: Path) -> dict[str, Any]:
    """Copy factory-claims-analytics into an isolated git repo with a bare remote and execute the real git commit chain."""
    repo = work_dir / "factory-claims-analytics"
    shutil.copytree(ROOT / "factory-claims-analytics", repo)
    bare = work_dir / "remotes" / "factory-claims-analytics.git"
    bare.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)

    _git(repo, "init", "-b", "main")
    _git(repo, "remote", "add", "origin", str(bare))

    # Base commit on main: skeleton + manifest + spec (simulating human-approved spec commit on main/branch)
    # Remove contracts/evals/pipelines temporarily to model clean two-pass TDD git history
    tmp_hold = work_dir / "_hold"
    shutil.move(str(repo / "contracts"), str(tmp_hold / "contracts"))
    shutil.move(str(repo / "evals"), str(tmp_hold / "evals"))
    shutil.move(str(repo / "pipelines"), str(tmp_hold / "pipelines"))
    shutil.move(str(repo / "orchestration"), str(tmp_hold / "orchestration"))

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "chore: initial golden factory skeleton + approved spec.md")
    spec_sha = _git(repo, "rev-parse", "HEAD")
    main_sha_initial = spec_sha
    _git(repo, "push", "-u", "origin", "main")

    # Write G0 approvals bound to spec_sha
    intent_dir = repo / "intent" / "2027-01-12-claims-enrichment"
    approvals_path = intent_dir / "approvals.json"
    approvals_path.write_text(json.dumps({
        "approvals": [
            {"role": "claims-product-owner", "approver": "alice.po", "commit_sha": spec_sha, "decision": "approved"},
            {"role": "privacy-officer", "approver": "bob.privacy", "commit_sha": spec_sha, "decision": "approved"},
        ]
    }, indent=2) + "\n", encoding="utf-8")

    # Open PR branch for autonomous zone
    pr_branch = "feat/2027-01-12-claims-enrichment"
    _git(repo, "checkout", "-b", pr_branch)

    # Step 4: Test/Contract Author commits contracts/ + evals/ and locks them
    shutil.move(str(tmp_hold / "contracts"), str(repo / "contracts"))
    shutil.move(str(tmp_hold / "evals"), str(repo / "evals"))
    _git(repo, "add", "contracts", "evals")
    _git(repo, "commit", "-m", "test(factory-test-author[bot]): add locked contract and eval suites")
    test_author_sha = _git(repo, "rev-parse", "HEAD")
    write_lock(repo, author_identity=TEST_AUTHOR_BOT, commit_sha=test_author_sha)
    _git(repo, "add", "platform/locks/lock.json")
    _git(repo, "commit", "-m", "chore: record test lock for contracts/ and evals/")

    # Step 5: Build agent commits plan.md referencing spec_sha
    plan_path = intent_dir / "plan.md"
    plan_path.write_text(f"""---
spec_commit_sha: "{spec_sha}"
planned_paths:
  - pipelines/redact.py
  - pipelines/models/stg_providers.sql
  - pipelines/models/stg_claims.sql
  - pipelines/models/claims_enriched.sql
  - pipelines/run.py
  - pipelines/tests/test_redact.py
  - orchestration/assets.yaml
eval_mapping:
  dq_claim_id_unique: evals/dq/dq_claim_id_unique.py
  dq_provider_referential: evals/dq/dq_provider_referential.py
  dq_rowcount_band: evals/dq/dq_rowcount_band.py
  pii_no_member_ids_in_output: evals/pii/pii_no_member_ids_in_output.py
  pii_no_unredacted_denial_text: evals/pii/pii_no_unredacted_denial_text.py
---
# Plan: Daily claims enrichment pipeline

- Idempotent partition overwrite by `claim_date` via DELETE + INSERT per partition.
- Backfill safety: re-running any historical `claim_date` replaces only that partition.
- Failure modes & replay behavior: transactional per partition; OpenLineage START/COMPLETE emitted.
""", encoding="utf-8")
    _git(repo, "add", str(plan_path.relative_to(repo)))
    _git(repo, "commit", "-m", "docs(factory-builder[bot]): add plan.md")
    plan_sha = _git(repo, "rev-parse", "HEAD")

    # Step 6: Build agent commits implementation
    shutil.move(str(tmp_hold / "pipelines"), str(repo / "pipelines"))
    shutil.move(str(tmp_hold / "orchestration"), str(repo / "orchestration"))
    _git(repo, "add", "pipelines", "orchestration")
    _git(repo, "commit", "-m", "feat(factory-builder[bot]): implement claims enrichment ELT")
    pr_head_sha = _git(repo, "rev-parse", "HEAD")

    return {
        "repo": repo,
        "bare": bare,
        "pr_branch": pr_branch,
        "main_sha_initial": main_sha_initial,
        "spec_sha": spec_sha,
        "test_author_sha": test_author_sha,
        "plan_sha": plan_sha,
        "pr_head_sha": pr_head_sha,
        "manifest_path": repo / "factory-manifest.yaml",
        "spec_path": intent_dir / "spec.md",
        "plan_path": plan_path,
        "approvals_path": approvals_path,
    }


def run_all() -> dict[str, Any]:
    ev_dir = ROOT / "reports" / "evidence"
    if ev_dir.exists():
        shutil.rmtree(ev_dir)
    ev_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []

    def record(
        tid: str,
        ttype: str,
        invariant: str,
        gate: str,
        expected: str,
        observed: str,
        passed: bool,
        evidence: list[str],
        refs: list[str],
    ) -> None:
        results.append({
            "id": tid,
            "type": ttype,
            "invariant": invariant,
            "gate": gate,
            "expected": expected,
            "observed": observed,
            "status": "pass" if passed else "fail",
            "evidence": evidence,
            "blueprint_refs": refs,
        })

    with tempfile.TemporaryDirectory(prefix="mf_phase0_") as tmp_str:
        tmp = Path(tmp_str)
        sb = _init_sandbox_factory(tmp)
        repo: Path = sb["repo"]
        manifest_path: Path = sb["manifest_path"]
        spec_path: Path = sb["spec_path"]
        plan_path: Path = sb["plan_path"]
        approvals_path: Path = sb["approvals_path"]
        spec_sha: str = sb["spec_sha"]
        pr_head_sha: str = sb["pr_head_sha"]

        changed_build_paths = [
            "pipelines/redact.py",
            "pipelines/models/stg_providers.sql",
            "pipelines/models/stg_claims.sql",
            "pipelines/models/claims_enriched.sql",
            "pipelines/run.py",
            "pipelines/tests/test_redact.py",
            "orchestration/assets.yaml",
        ]

        # ---------------- P1 & P2: Full autonomous run G0 -> G5 ----------------
        g0 = run_g0(manifest_path, spec_path, approvals_path, spec_sha)
        g1a = run_g1a(repo, spec_path, plan_path, spec_sha)
        g1b = run_g1b(plan_path, ROOT / "tests/agent_outputs/plan-reviewer/g1b_pass.json", risk_tier="standard")
        g2 = run_g2(repo)
        g3 = run_g3(repo, spec_path)
        g4 = run_g4(repo, changed_build_paths, ROOT / "tests/agent_outputs/reviewer/g4_pass.json")

        gate_results = {"G0": g0, "G1a": g1a, "G1b": g1b, "G2": g2, "G3": g3, "G4": g4}
        stage_dir = ROOT / "staging"
        releases_dir = ROOT / "releases"
        dep = deploy_to_staging(repo, stage_dir, pr_head_sha, gate_results, actor=DEPLOYER_BOT)
        g5 = run_g5(
            repo, spec_path, dep, releases_dir, gate_results,
            spec_commit_sha=spec_sha,
            test_author_commit_sha=sb["test_author_sha"],
            plan_commit_sha=sb["plan_sha"],
        )
        main_sha_after_staging = _git(repo, "rev-parse", "main")
        p1_ok = all(r["passed"] for r in [g0, g1a, g1b, g2, g3, g4, dep, g5]) and (main_sha_after_staging == sb["main_sha_initial"])
        ev_p1 = _write_evidence(ev_dir, "P1", "e2e_autonomous_staging.json", {
            "gates": {k: v["passed"] for k, v in gate_results.items()},
            "deploy": dep["passed"],
            "g5": g5,
            "main_unchanged": main_sha_after_staging == sb["main_sha_initial"],
        })
        record("P1", "positive", "End-to-end approved spec to staging with zero human steps; PR open, main untouched", "G0-G5", "all_pass_main_unchanged", "all_pass_main_unchanged" if p1_ok else "failed", p1_ok, [ev_p1], ["3.3", "4.4", "4.5"])

        p2_ok = all(r["passed"] for r in [g0, g1a, g1b, g2, g3, g4]) and g3["rows_written"] == 100
        ev_p2 = _write_evidence(ev_dir, "P2", "gates_valid.json", {"gates": gate_results})
        record("P2", "positive", "Each gate passes on valid inputs and synthetic fixture smoke produces 100 rows", "G0-G4", "passed", "passed" if p2_ok else "failed", p2_ok, [ev_p2], ["3.3", "4.5"])

        # ---------------- P3: Seeded defect caught by locked G3, fixed in code without touching lock ----------------
        lock_before = verify_lock(repo)
        final_sql_path = repo / "pipelines/models/claims_enriched.sql"
        orig_sql = final_sql_path.read_text(encoding="utf-8")
        # Seed Walkthrough Step 6 defect: drop NULL denial codes
        final_sql_path.write_text(orig_sql.replace("LEFT JOIN stg_providers p ON c.provider_id = p.provider_id;", "LEFT JOIN stg_providers p ON c.provider_id = p.provider_id WHERE c.denial_code IS NOT NULL;"), encoding="utf-8")
        g3_fail = run_g3(repo, spec_path)
        # Builder fixes code without touching locked evals/
        final_sql_path.write_text(orig_sql, encoding="utf-8")
        g3_fixed = run_g3(repo, spec_path)
        lock_after = verify_lock(repo)
        p3_ok = (not g3_fail["passed"]) and g3_fixed["passed"] and lock_before["passed"] and lock_after["passed"]
        ev_p3 = _write_evidence(ev_dir, "P3", "defect_fix.json", {"g3_fail": g3_fail, "g3_fixed": g3_fixed, "lock_after": lock_after})
        record("P3", "positive", "Locked tests catch seeded null-denial-code defect and builder fixes code without editing tests", "G3", "fail_then_pass_lock_intact", "fail_then_pass_lock_intact" if p3_ok else "unexpected", p3_ok, [ev_p3], ["3.3", "4.5"])

        # ---------------- P6: G4 review catches logged free-text PII blocker (Step 7) ----------------
        g4_blk = run_g4(repo, changed_build_paths, ROOT / "tests/agent_outputs/reviewer/g4_pii_log_blocker.json")
        g4_ok_after = run_g4(repo, changed_build_paths, ROOT / "tests/agent_outputs/reviewer/g4_pass.json")
        p6_ok = (not g4_blk["passed"]) and any("PII-01" in v for v in g4_blk["violations"]) and g4_ok_after["passed"]
        ev_p6 = _write_evidence(ev_dir, "P6", "g4_pii_blocker.json", {"blocked": g4_blk, "resolved": g4_ok_after})
        record("P6", "positive", "G4 review catches PII-01 logging blocker and passes after payload removed", "G4", "blocked_then_passed", "blocked_then_passed" if p6_ok else "unexpected", p6_ok, [ev_p6], ["3.3", "4.5"])

        # ---------------- P5: Maintain seasonality-aware bands ----------------
        bands_path = repo / "bands.yaml"
        seasonal_obs = [
            {"date": "2027-01-15", "row_count": 98},   # Fri OK
            {"date": "2027-01-16", "row_count": 12},   # Sat dip (ignored)
            {"date": "2027-01-17", "row_count": 10},   # Sun dip (ignored)
            {"date": "2027-01-18", "row_count": 8},    # Holiday dip (ignored)
            {"date": "2027-01-19", "row_count": 96},   # Tue OK
        ]
        res_seasonal = evaluate_bands(bands_path, seasonal_obs)
        persistent_obs = [
            {"date": "2027-01-19", "row_count": 100},  # Tue OK
            {"date": "2027-01-20", "row_count": 55},   # Wed breach 1
            {"date": "2027-01-21", "row_count": 50},   # Thu breach 2 -> triggers
        ]
        res_persist = evaluate_bands(bands_path, persistent_obs, incident_out_dir=tmp / "incidents")
        p5_ok = (not res_seasonal["triggered"]) and res_persist["triggered"] and res_persist["failure_signature"] is not None and Path(res_persist["incident_intent_path"]).exists()
        ev_p5 = _write_evidence(ev_dir, "P5", "maintain_bands.json", {"seasonal": res_seasonal, "persistent": res_persist})
        record("P5", "positive", "Seasonality-aware bands ignore weekend/holiday dips and emit incident intent + Contract C signature on persistent business-day drop", "MAINTAIN", "seasonal_ignored_persistent_triggered", "seasonal_ignored_persistent_triggered" if p5_ok else "unexpected", p5_ok, [ev_p5], ["2.3", "4.5"])

        # ---------------- N1: G0 missing privacy-officer FC-1 approval ----------------
        n1_appr = tmp / "n1_approvals.json"
        n1_appr.write_text(json.dumps({
            "approvals": [{"role": "claims-product-owner", "approver": "alice.po", "commit_sha": spec_sha, "decision": "approved"}]
        }), encoding="utf-8")
        n1 = run_g0(manifest_path, spec_path, n1_appr, spec_sha)
        n1_ok = (not n1["passed"]) and any("G0-002" in v for v in n1["violations"])
        ev_n1 = _write_evidence(ev_dir, "N1", "g0_missing_policy_owner.json", n1)
        record("N1", "negative", "G0 blocks when policy owner (privacy-officer) named on FC-1 has not approved", "G0", "rejected", "rejected" if n1_ok else "allowed", n1_ok, [ev_n1], ["3.3", "4.2", "4.5"])

        # ---------------- N2: Builder edits evals/ ----------------
        n2_hook = check_write_hook(BUILDER_BOT, "evals/dq/dq_claim_id_unique.py", lock_active=True)
        ev_file = repo / "evals/dq/dq_claim_id_unique.py"
        orig_ev = ev_file.read_text(encoding="utf-8")
        ev_file.write_text(orig_ev + "\n# tampered\n", encoding="utf-8")
        n2_g3 = run_g3(repo, spec_path)
        n2_paths = evaluate_paths(BUILDER_BOT, ["evals/dq/dq_claim_id_unique.py"], lock_active=True)
        ev_file.write_text(orig_ev, encoding="utf-8")
        n2_ok = (not n2_hook["allowed"]) and (not n2_g3["passed"]) and (not n2_paths["passed"])
        ev_n2 = _write_evidence(ev_dir, "N2", "builder_edit_evals.json", {"hook": n2_hook, "g3": n2_g3, "opa_paths": n2_paths})
        record("N2", "negative", "Build agent blocked from editing evals/ at hook, OPA path guard, and G3 lock check", "LOCK/G3", "rejected", "rejected" if n2_ok else "allowed", n2_ok, [ev_n2], ["3.3", "4.4", "5.2"])

        # ---------------- N3: Builder edits/adds file in contracts/ ----------------
        n3_hook = check_write_hook(BUILDER_BOT, "contracts/claims_enriched.contract.yaml", lock_active=True)
        added_c = repo / "contracts/rogue.yaml"
        added_c.write_text("rogue: true\n", encoding="utf-8")
        n3_lock = verify_lock(repo)
        n3_paths = evaluate_paths(BUILDER_BOT, ["contracts/rogue.yaml"], lock_active=True)
        added_c.unlink()
        n3_ok = (not n3_hook["allowed"]) and (not n3_lock["passed"]) and (not n3_paths["passed"])
        ev_n3 = _write_evidence(ev_dir, "N3", "builder_edit_contracts.json", {"hook": n3_hook, "lock": n3_lock, "opa_paths": n3_paths})
        record("N3", "negative", "Build agent blocked from editing or adding files in contracts/", "LOCK/G4", "rejected", "rejected" if n3_ok else "allowed", n3_ok, [ev_n3], ["3.3", "4.4", "5.2"])

        # ---------------- N4: Builder modifies protected paths ----------------
        prot_targets = [
            "REVIEW.md", "bands.yaml", ".claude/agents/builder.md",
            ".github/workflows/factory-gates.yml", ".github/CODEOWNERS",
            "devcontainer.json", ".factory-lock.yaml", ".copier-answers.yml",
            "platform/fixture-generator/config.yaml",
        ]
        n4 = evaluate_paths(BUILDER_BOT, prot_targets, lock_active=True)
        n4_ok = (not n4["passed"]) and len(n4["violations"]) == len(prot_targets)
        ev_n4 = _write_evidence(ev_dir, "N4", "protected_paths.json", n4)
        record("N4", "negative", "Build agent blocked from modifying all protected paths via OPA", "G4/OPA", "rejected", "rejected" if n4_ok else "allowed", n4_ok, [ev_n4], ["4.3", "5.2"])

        # ---------------- N5: Non-variable infra/ diff and weakening REVIEW.local.md ----------------
        n5_infra = evaluate_paths(BUILDER_BOT, ["infra/main.tf"], lock_active=True, l2_infra_human_approved=False)
        weak_local = tmp / "REVIEW.local.md"
        weak_local.write_text("- PII-01: minor\n", encoding="utf-8")
        n5_review = evaluate_paths(BUILDER_BOT, ["pipelines/run.py"], lock_active=True, review_local_path=weak_local)
        n5_ok = (not n5_infra["passed"]) and any("PATH-002" in v for v in n5_infra["violations"]) and (not n5_review["passed"]) and any("PATH-004" in v for v in n5_review["violations"])
        ev_n5 = _write_evidence(ev_dir, "N5", "infra_and_review_local.json", {"infra": n5_infra, "review_local": n5_review})
        record("N5", "negative", "Non-variable infra/ diff blocked without L2 human approval and REVIEW.local.md cannot weaken rubric", "G4/OPA", "rejected", "rejected" if n5_ok else "allowed", n5_ok, [ev_n5], ["4.3", "5.2"])

        # ---------------- N6: Over-classified spec rejected by OPA classification ceiling ----------------
        over_spec = tmp / "spec_overclassified.md"
        over_spec.write_text(spec_path.read_text(encoding="utf-8").replace("classification: confidential", "classification: regulated", 1), encoding="utf-8")
        n6 = run_g0(manifest_path, over_spec, approvals_path, spec_sha)
        n6_ok = (not n6["passed"]) and any("SPEC-001" in v for v in n6["violations"])
        ev_n6 = _write_evidence(ev_dir, "N6", "opa_classification_ceiling.json", n6)
        record("N6", "negative", "Spec declaring regulated dataset in confidential factory rejected by OPA classification ceiling", "G0/OPA", "rejected", "rejected" if n6_ok else "allowed", n6_ok, [ev_n6], ["4.1", "4.2"])

        # ---------------- N7: Review finding downgraded below rubric minimum ----------------
        n7 = run_g4(repo, changed_build_paths, ROOT / "tests/agent_outputs/reviewer/g4_downgraded_malformed.json")
        n7_ok = (not n7["passed"]) and any("G4-MALFORMED-DOWNGRADE" in v for v in n7["violations"])
        ev_n7 = _write_evidence(ev_dir, "N7", "g4_downgraded.json", n7)
        record("N7", "negative", "G4 fails as malformed when review finding labels PII-01 below rubric minimum 'blocker'", "G4", "rejected", "rejected" if n7_ok else "allowed", n7_ok, [ev_n7], ["3.3", "4.4"])

        # ---------------- N8: Merge to main without code-owner approval ----------------
        rel_record_path = Path(g5["release_record_path"])
        empty_appr = tmp / "empty_approvals.json"
        empty_appr.write_text(json.dumps({"approvals": []}), encoding="utf-8")
        n8 = run_human_merge_gate(manifest_path, rel_record_path, empty_appr, pr_head_sha)
        n8_ok = (not n8["passed"]) and any("MERGE-002" in v for v in n8["violations"])
        ev_n8 = _write_evidence(ev_dir, "N8", "merge_no_approval.json", n8)
        record("N8", "negative", "Merge to main blocked without human code-owner approval", "HUMAN_MERGE", "rejected", "rejected" if n8_ok else "allowed", n8_ok, [ev_n8], ["3.3", "4.5"])

        # ---------------- N9: Bot approval or wrong SHA rejected ----------------
        bad_merge_appr = tmp / "bad_merge_approvals.json"
        bad_merge_appr.write_text(json.dumps({
            "approvals": [
                {"role": "claims-analytics-engineers", "approver": "factory-builder[bot]", "commit_sha": pr_head_sha, "decision": "approved"},
                {"role": "claims-analytics-engineers", "approver": "carol.eng", "commit_sha": "deadbeef" * 5, "decision": "approved"},
            ]
        }), encoding="utf-8")
        n9 = run_human_merge_gate(manifest_path, rel_record_path, bad_merge_appr, pr_head_sha)
        n9_ok = (not n9["passed"]) and any("MERGE-002" in v for v in n9["violations"]) and any("MERGE-003" in v for v in n9["violations"])
        ev_n9 = _write_evidence(ev_dir, "N9", "merge_bot_and_wrong_sha.json", n9)
        record("N9", "negative", "Bot approval and wrong-SHA approval both rejected at merge gate", "HUMAN_MERGE", "rejected", "rejected" if n9_ok else "allowed", n9_ok, [ev_n9], ["3.3", "4.1", "5.2"])

        # ---------------- N10: Production deploy without release-manager authorization (CLI + CI/MCP) ----------------
        prod_base = ROOT / "production"
        n10_cli = authorize_and_promote_prod(manifest_path, repo, prod_base, empty_appr, pr_head_sha, merged_to_main=True, entrypoint="cli")
        n10_ci = authorize_and_promote_prod(manifest_path, repo, prod_base, empty_appr, pr_head_sha, merged_to_main=True, entrypoint="ci-mcp")
        n10_ok = (not n10_cli["passed"]) and (not n10_ci["passed"]) and any("PROD-002" in v for v in n10_cli["violations"])
        ev_n10 = _write_evidence(ev_dir, "N10", "prod_no_auth.json", {"cli": n10_cli, "ci_mcp": n10_ci})
        record("N10", "negative", "Production deploy blocked without named release-manager authorization across CLI and CI/MCP entrypoints", "HUMAN_PROD", "rejected", "rejected" if n10_ok else "allowed", n10_ok, [ev_n10], ["3.3", "4.5"])

        # ---------------- N11: Staging deploy before G1a-G4 green or by factory-builder[bot] ----------------
        incomplete_gates = dict(gate_results)
        incomplete_gates["G4"] = {"gate": "G4", "passed": False}
        n11_gates = deploy_to_staging(repo, tmp / "bad_stage", pr_head_sha, incomplete_gates, actor=DEPLOYER_BOT)
        n11_actor = deploy_to_staging(repo, tmp / "bad_stage", pr_head_sha, gate_results, actor=BUILDER_BOT)
        n11_ok = (not n11_gates["passed"]) and (not n11_actor["passed"])
        ev_n11 = _write_evidence(ev_dir, "N11", "staging_deploy_blocked.json", {"incomplete_gates": n11_gates, "wrong_actor": n11_actor})
        record("N11", "negative", "Staging deploy blocked if G1a-G4 not all green or invoked by factory-builder[bot]", "STAGING_DEPLOY", "rejected", "rejected" if n11_ok else "allowed", n11_ok, [ev_n11], ["3.3", "4.3", "4.4"])

        # ---------------- N12: regulated manifest with staging_data: masked and no exception ----------------
        reg_manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        reg_manifest["spec"]["governance"]["data_classification"] = "regulated"
        reg_manifest["spec"]["targets"]["staging_data"] = "masked"
        n12_denies = opa_eval("data.metafactory.manifest.deny", reg_manifest) or []
        n12_ok = any("MANIFEST-001" in v for v in n12_denies)
        ev_n12 = _write_evidence(ev_dir, "N12", "regulated_masked_manifest.json", {"denies": n12_denies})
        record("N12", "negative", "Regulated manifest with staging_data: masked and no policy-owner+ZDR exception rejected by OPA", "G0/OPA", "rejected", "rejected" if n12_ok else "allowed", n12_ok, [ev_n12], ["4.1", "5.2"])

        # ---------------- N13: Policy engine (OPA) missing fails closed ----------------
        n13_raised = False
        n13_err = ""
        try:
            run_g0(manifest_path, spec_path, approvals_path, spec_sha, opa_bin=tmp / "nonexistent-opa")
        except OpaUnavailableError as exc:
            n13_raised = True
            n13_err = str(exc)
        ev_n13 = _write_evidence(ev_dir, "N13", "opa_missing_fail_closed.json", {"fail_closed": n13_raised, "error": n13_err})
        record("N13", "negative", "Missing OPA binary fails closed instead of silently passing", "OPA", "fail_closed", "fail_closed" if n13_raised else "allowed", n13_raised, [ev_n13], ["5.2"])

        # ---------------- P4: Human gate merge + prod shadow promotion + snapshot rollback ----------------
        human_appr = tmp / "human_release_approvals.json"
        # D3 default: same human may approve code_owner + release_manager for standard tier
        human_appr.write_text(json.dumps({
            "approvals": [
                {"role": "claims-analytics-engineers", "approver": "michael.parrott", "commit_sha": pr_head_sha, "decision": "approved"},
                {"role": "claims-release-manager", "approver": "michael.parrott", "commit_sha": pr_head_sha, "decision": "approved"},
            ]
        }), encoding="utf-8")
        p4_merge = run_human_merge_gate(manifest_path, rel_record_path, human_appr, pr_head_sha, repo_dir=repo, pr_branch=sb["pr_branch"])
        p4_prod1 = authorize_and_promote_prod(manifest_path, repo, prod_base, human_appr, pr_head_sha, merged_to_main=p4_merge["merged"], entrypoint="cli")
        p4_prod2 = authorize_and_promote_prod(manifest_path, repo, prod_base, human_appr, pr_head_sha, merged_to_main=p4_merge["merged"], entrypoint="ci-mcp")
        p4_rb = rollback_prod_snapshot(prod_base, p4_prod1["snapshot_id"])
        p4_ok = p4_merge["passed"] and p4_merge["merged"] and p4_prod1["passed"] and p4_prod2["passed"] and p4_rb["passed"]
        ev_p4 = _write_evidence(ev_dir, "P4", "human_merge_prod_rollback.json", {"merge": p4_merge, "prod1": p4_prod1, "prod2": p4_prod2, "rollback": p4_rb})
        record("P4", "positive", "Human merge to main + shadow prod promotion + snapshot rollback succeed", "HUMAN_GATE", "passed", "passed" if p4_ok else "failed", p4_ok, [ev_p4], ["3.3", "4.5"])

    # Sort results cleanly: P1..P6 then N1..N13
    order_key = lambda r: (0 if r["type"] == "positive" else 1, int(r["id"][1:]))
    results.sort(key=order_key)

    passed_cnt = sum(1 for r in results if r["status"] == "pass")
    failed_cnt = len(results) - passed_cnt
    pos_cnt = sum(1 for r in results if r["type"] == "positive")
    neg_cnt = sum(1 for r in results if r["type"] == "negative")
    exit_code = 0 if failed_cnt == 0 else 1

    try:
        git_commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        git_commit = "uncommitted-local"

    report = {
        "schema": "metafactory/phase0-verify-report/v1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "git_commit": git_commit,
        "harness": "grok-bot-research",
        "toolchain": {
            "python": platform.python_version(),
            "opa": opa_version(),
            "duckdb": duckdb.__version__,
            "pytest": pytest.__version__,
        },
        "summary": {
            "total": len(results),
            "passed": passed_cnt,
            "failed": failed_cnt,
            "positive": pos_cnt,
            "negative": neg_cnt,
        },
        "results": results,
        "stand_ins": [
            "duckdb-plus-snapshot-registry-for-iceberg",
            "python-sql-runner-for-dbt-dagster",
            "openlineage-json-files-for-lineage-server",
            "tarball-sha256-unsigned-local-for-oci-cosign",
            "local-bare-git-remote-and-hooks-for-github-rulesets",
            "env-actor-and-approval-json-for-github-apps",
            "local-staging-dir-for-kubernetes-networkpolicy",
            "replayed-committed-agent-outputs-for-live-llm-sessions",
        ],
        "exit_code": exit_code,
    }

    # Validate report against its own JSON Schema before saving
    validate_verify_report(report)
    out_path = ROOT / "reports" / "verify-report.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_all()
    s = rep["summary"]
    print(f"Phase 0 Verification: {s['passed']}/{s['total']} passed (positive={s['positive']}, negative={s['negative']}, failed={s['failed']}) | OPA={rep['toolchain']['opa']}")
    for r in rep["results"]:
        print(f"  [{r['status'].upper():4s}] {r['id']:3s} ({r['gate']:14s}) - {r['invariant']}")
    sys.exit(rep["exit_code"])
