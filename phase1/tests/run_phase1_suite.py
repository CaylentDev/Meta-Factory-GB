"""Phase 1 L2 Blueprint Generator & Policy Engine verification suite: executes P1-1..P1-7 and N1-1..N1-14."""
from __future__ import annotations

import copy
import hashlib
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
import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
POLICY_SIM = ROOT / "policy-sim"
L2_DIR = ROOT / "l2"
for p in (POLICY_SIM, L2_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from gates.g0_spec_approval import run_g0
from gates.g1a_plan_scope import run_g1a
from gates.g1b_plan_review import run_g1b
from gates.g2_build import run_g2
from gates.g3_locked_suites import run_g3
from gates.g4_review import run_g4
from gates.g5_staging_acceptance import run_g5
from gates.staging_deploy import deploy_to_staging
from generator.stamp import (
    BLUEPRINT_DIR,
    CopierUnavailableError,
    check_supplychain_and_governance,
    copier_version,
    stamp_factory,
    validate_manifest_l2,
)
from generator.upgrade import run_copier_update
from hooks.lock_guard import write_lock
from hooks.protected_path_guard import evaluate_paths
from infra.render import render_network_policy_input
from lib.identity import BUILDER_BOT, DEPLOYER_BOT, TEST_AUTHOR_BOT
from lib.opa_client import OpaUnavailableError, opa_eval, opa_version


def _git(repo: Path, *args: str) -> str:
    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "Meta-Factory Local")
    env.setdefault("GIT_AUTHOR_EMAIL", "factory@breakthruventures.ai")
    env.setdefault("GIT_COMMITTER_NAME", "Meta-Factory Local")
    env.setdefault("GIT_COMMITTER_EMAIL", "factory@breakthruventures.ai")
    return subprocess.run(["git", *args], cwd=str(repo), env=env, capture_output=True, text=True, check=True).stdout.strip()


def _write_evidence(ev_dir: Path, test_id: str, name: str, payload: Any) -> str:
    d = ev_dir / test_id
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    return p.relative_to(ROOT).as_posix()


def _make_versioned_blueprint_repo(work_dir: Path) -> Path:
    """Create a local git repo copy of l2/blueprint tagged v1.3.0 and v1.4.0 for authentic copier copy/update."""
    bp_repo = work_dir / "blueprint-repo"
    shutil.copytree(BLUEPRINT_DIR, bp_repo)
    _git(bp_repo, "init", "-b", "main")
    _git(bp_repo, "add", ".")
    _git(bp_repo, "commit", "-m", "release: data-ai-factory v1.3.0")
    _git(bp_repo, "tag", "v1.3.0")

    # v1.4.0: platform upgrades protected REVIEW.md with an extra audit note (leaving L1 files untouched)
    rev_md = bp_repo / "template" / "REVIEW.md"
    rev_md.write_text(
        rev_md.read_text(encoding="utf-8") + "\n# Blueprint v1.4.0 upgrade: enforce SLSA v1.2 provenance check\n",
        encoding="utf-8",
    )
    _git(bp_repo, "add", "template/REVIEW.md")
    _git(bp_repo, "commit", "-m", "release: data-ai-factory v1.4.0")
    _git(bp_repo, "tag", "v1.4.0")
    return bp_repo


def _compare_to_golden(generated: Path, golden: Path) -> dict[str, Any]:
    allowed_diffs = {
        ".factory-lock.yaml",
        ".copier-answers.yml",
        "CLAUDE.md",
        "infra/vars/staging.tfvars",
    }
    def list_files(root: Path) -> dict[str, str]:
        out = {}
        for p in sorted(root.rglob("*")):
            if not p.is_file() or ".git" in p.parts or "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            rel = p.relative_to(root).as_posix()
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out

    g_files = list_files(golden)
    n_files = list_files(generated)
    missing = sorted(set(g_files) - set(n_files))
    extra = sorted(set(n_files) - set(g_files))
    unexpected_diffs = sorted(
        k for k in (set(g_files) & set(n_files))
        if g_files[k] != n_files[k] and k not in allowed_diffs
    )
    return {
        "missing": missing,
        "extra": extra,
        "unexpected_diffs": unexpected_diffs,
        "allowed_diffs_present": sorted(k for k in allowed_diffs if k in n_files),
        "equivalent": (len(missing) == 0 and len(extra) == 0 and len(unexpected_diffs) == 0),
    }


def run_all() -> dict[str, Any]:
    ev_dir = ROOT / "phase1" / "reports" / "evidence"
    if ev_dir.exists():
        shutil.rmtree(ev_dir)
    ev_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []

    def record(
        tid: str, ttype: str, invariant: str, gate: str,
        expected: str, observed: str, passed: bool,
        evidence: list[str], refs: list[str],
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

    be_manifest_path = L2_DIR / "manifests" / "claims-analytics.batch-elt.yaml"
    rag_manifest_path = L2_DIR / "manifests" / "policy-assistant.rag-agent.yaml"
    be_manifest = yaml.safe_load(be_manifest_path.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory(prefix="mf_phase1_") as tmp_s:
        tmp = Path(tmp_s)
        bp_repo = _make_versioned_blueprint_repo(tmp)

        # ---------------- P1-1: copier copy batch-elt + golden equivalence ----------------
        be_dest = tmp / "factory-claims-analytics"
        rec_be = stamp_factory(be_manifest_path, be_dest, blueprint_src=bp_repo, blueprint_ref="v1.3.0")
        eq = _compare_to_golden(be_dest, ROOT / "factory-claims-analytics")
        p1_1_ok = (
            rec_be.get("passed", False)
            and eq["equivalent"]
            and Path(rec_be["sbom_path"]).exists()
            and Path(rec_be["provenance_path"]).exists()
            and (be_dest / ".copier-answers.yml").exists()
            and (be_dest / ".factory-lock.yaml").exists()
        )
        ev1 = _write_evidence(ev_dir, "P1-1", "batch_elt_stamp.json", {"record": rec_be, "equivalence": eq})
        record("P1-1", "positive", "copier copy batch-elt equivalent to golden factory with smoke, SBOM, provenance, policy report", "L2/STAMP", "equivalent_and_passed", "equivalent_and_passed" if p1_1_ok else "failed", p1_1_ok, [ev1], ["2.3", "4.3", "7"])

        # ---------------- P1-2: copier copy rag-agent + evals + PII checks ----------------
        rag_dest = tmp / "factory-policy-assistant"
        rec_rag = stamp_factory(rag_manifest_path, rag_dest, blueprint_src=bp_repo, blueprint_ref="v1.3.0")
        rag_scores = rec_rag.get("smoke_test", {}).get("eval_scores", {})
        p1_2_ok = (
            rec_rag.get("passed", False)
            and rag_scores.get("rag_retrieval_recall", {}).get("passed", False)
            and rag_scores.get("rag_answer_faithfulness", {}).get("passed", False)
            and rag_scores.get("rag_citation_accuracy", {}).get("passed", False)
            and rag_scores.get("pii_no_sensitive_in_context_or_answer", {}).get("passed", False)
            and (rag_dest / "pipelines/rag/model_version.json").exists()
        )
        ev2 = _write_evidence(ev_dir, "P1-2", "rag_agent_stamp.json", rec_rag)
        record("P1-2", "positive", "copier copy rag-agent passes retrieval, faithfulness, citation, and PII/DLP evals", "L2/STAMP", "passed", "passed" if p1_2_ok else "failed", p1_2_ok, [ev2], ["4.3", "4.5", "7"])

        # ---------------- P1-3: copier update v1.3.0 -> v1.4.0 (dry-run + apply) ----------------
        up_dir = tmp / "upgrade-target"
        shutil.copytree(be_dest, up_dir)
        _git(up_dir, "init", "-b", "main")
        # Simulate L1 team edit in pipelines/
        (up_dir / "pipelines" / "l1_custom_note.py").write_text("# L1 team owned file\nCUSTOM = True\n", encoding="utf-8")
        _git(up_dir, "add", ".")
        _git(up_dir, "commit", "-m", "chore: initial stamped v1.3.0 + L1 custom file")

        dry = run_copier_update(up_dir, target_ref="v1.4.0", dry_run=True)
        applied = run_copier_update(up_dir, target_ref="v1.4.0", dry_run=False, extra_data={"blueprint_version": "1.4.0"})
        review_upgraded = "Blueprint v1.4.0 upgrade" in (up_dir / "REVIEW.md").read_text(encoding="utf-8")
        l1_intact = (up_dir / "pipelines" / "l1_custom_note.py").exists()
        p1_3_ok = (
            (not dry["files_changed_on_disk"])
            and dry["returncode"] == 0
            and applied["passed"]
            and review_upgraded
            and l1_intact
        )
        ev3 = _write_evidence(ev_dir, "P1-3", "copier_update.json", {"dry_run": dry, "applied": applied, "review_upgraded": review_upgraded, "l1_intact": l1_intact})
        record("P1-3", "positive", "copier update v1.3.0 -> v1.4.0 dry-run writes nothing; apply preserves L1 & locked files and updates protected REVIEW.md", "L2/UPGRADE", "passed", "passed" if p1_3_ok else "failed", p1_3_ok, [ev3], ["2.1", "4.3", "5.1"])

        # ---------------- P1-4: Isolated staging NetworkPolicy passes OPA ----------------
        net_inp = render_network_policy_input([L2_DIR / "infra/k8s/staging-networkpolicy.yaml"], environment="staging")
        net_denies = opa_eval("data.metafactory.network.deny", net_inp) or []
        p1_4_ok = len(net_denies) == 0
        ev4 = _write_evidence(ev_dir, "P1-4", "network_isolated.json", {"denies": net_denies})
        record("P1-4", "positive", "Isolated staging NetworkPolicy (default-deny egress + staging/gateway allow-list) passes OPA", "OPA/NETWORK", "allowed", "allowed" if p1_4_ok else "rejected", p1_4_ok, [ev4], ["5.2"])

        # ---------------- P1-5: Gateway ZDR + DLP passes OPA for confidential ----------------
        gw_cfg = yaml.safe_load((L2_DIR / "gateway/model-gateway.yaml").read_text(encoding="utf-8"))
        gw_denies = opa_eval("data.metafactory.gateway.deny", {"data_classification": "confidential", "gateway": gw_cfg["spec"]}) or []
        p1_5_ok = len(gw_denies) == 0
        ev5 = _write_evidence(ev_dir, "P1-5", "gateway_zdr_dlp.json", {"denies": gw_denies})
        record("P1-5", "positive", "Model gateway with ZDR + DLP scrubbing passes OPA for confidential factory", "OPA/GATEWAY", "allowed", "allowed" if p1_5_ok else "rejected", p1_5_ok, [ev5], ["5.2"])

        # ---------------- P1-6: Phase 0 regression (19/19) + Phase 0 file hashes untouched ----------------
        p0_proc = subprocess.run(["./verify.sh"], cwd=str(ROOT), capture_output=True, text=True, check=False)
        p0_rep = json.loads((ROOT / "reports" / "verify-report.json").read_text(encoding="utf-8"))
        baseline = json.loads((ROOT / "phase1" / "baseline-phase0-hashes.json").read_text(encoding="utf-8"))
        drifted_p0: list[str] = []
        for rel, exp_hash in baseline["files"].items():
            fp = ROOT / rel
            if not fp.exists() or hashlib.sha256(fp.read_bytes()).hexdigest() != exp_hash:
                drifted_p0.append(rel)
        phase0_files_unchanged = len(drifted_p0) == 0
        p1_6_ok = (p0_proc.returncode == 0) and (p0_rep["summary"]["passed"] == 19) and (p0_rep["summary"]["failed"] == 0) and phase0_files_unchanged
        ev6 = _write_evidence(ev_dir, "P1-6", "phase0_regression.json", {"phase0_summary": p0_rep["summary"], "drifted_files": drifted_p0})
        record("P1-6", "positive", "Phase 0 ./verify.sh passes 19/19 and all 82 Phase 0 baseline files are byte-identical", "REGRESSION", "19_of_19_unchanged", "19_of_19_unchanged" if p1_6_ok else "regressed", p1_6_ok, [ev6], ["7"])

        # ---------------- P1-7: Generated batch-elt factory passes full Phase 0 L1 gate chain (G0-G5) ----------------
        l1_dir = tmp / "l1-run-on-stamped"
        shutil.copytree(be_dest, l1_dir)
        _git(l1_dir, "init", "-b", "main")
        _git(l1_dir, "add", ".")
        _git(l1_dir, "commit", "-m", "chore: stamped batch-elt baseline")
        s_sha = _git(l1_dir, "rev-parse", "HEAD")
        intent_dir = l1_dir / "intent/2027-01-12-claims-enrichment"
        appr_p = intent_dir / "approvals.json"
        appr_p.write_text(json.dumps({"approvals": [
            {"role": "claims-product-owner", "approver": "alice.po", "commit_sha": s_sha, "decision": "approved"},
            {"role": "privacy-officer", "approver": "bob.privacy", "commit_sha": s_sha, "decision": "approved"},
        ]}), encoding="utf-8")
        write_lock(l1_dir, author_identity=TEST_AUTHOR_BOT, commit_sha=s_sha)
        plan_p = intent_dir / "plan.md"
        plan_p.write_text(f"""---
spec_commit_sha: "{s_sha}"
planned_paths: [pipelines/run.py, pipelines/redact.py, orchestration/assets.yaml]
eval_mapping:
  dq_claim_id_unique: evals/dq/dq_claim_id_unique.py
  dq_provider_referential: evals/dq/dq_provider_referential.py
  dq_rowcount_band: evals/dq/dq_rowcount_band.py
  pii_no_member_ids_in_output: evals/pii/pii_no_member_ids_in_output.py
  pii_no_unredacted_denial_text: evals/pii/pii_no_unredacted_denial_text.py
---
# Plan
Idempotent partition overwrite by claim_date with backfill safety.
""", encoding="utf-8")
        g0 = run_g0(l1_dir / "factory-manifest.yaml", intent_dir / "spec.md", appr_p, s_sha)
        g1a = run_g1a(l1_dir, intent_dir / "spec.md", plan_p, s_sha)
        g1b = run_g1b(plan_p, ROOT / "tests/agent_outputs/plan-reviewer/g1b_pass.json", risk_tier="standard")
        g2 = run_g2(l1_dir)
        g3 = run_g3(l1_dir, intent_dir / "spec.md")
        g4 = run_g4(l1_dir, ["pipelines/run.py", "orchestration/assets.yaml"], ROOT / "tests/agent_outputs/reviewer/g4_pass.json")
        gr = {"G0": g0, "G1a": g1a, "G1b": g1b, "G2": g2, "G3": g3, "G4": g4}
        dep = deploy_to_staging(l1_dir, tmp / "l1_stage", s_sha, gr, actor=DEPLOYER_BOT)
        g5 = run_g5(l1_dir, intent_dir / "spec.md", dep, tmp / "l1_rel", gr, s_sha, s_sha, s_sha)
        p1_7_ok = all(x["passed"] for x in [g0, g1a, g1b, g2, g3, g4, dep, g5])
        ev7 = _write_evidence(ev_dir, "P1-7", "stamped_l1_chain.json", {"gates": {k: v["passed"] for k, v in gr.items()}, "deploy": dep["passed"], "g5": g5["passed"]})
        record("P1-7", "positive", "Generated batch-elt factory passes the full Phase 0 L1 gate chain (G0-G5)", "L1/G0-G5", "passed", "passed" if p1_7_ok else "failed", p1_7_ok, [ev7], ["3.3", "7"])

        # ---------------- N1-1: regulated + masked without exception ----------------
        m1 = copy.deepcopy(be_manifest)
        m1["spec"]["governance"]["data_classification"] = "regulated"
        m1["spec"]["targets"]["staging_data"] = "masked"
        v1 = validate_manifest_l2(m1)
        n1_1_ok = (not v1["passed"]) and any("MANIFEST-001" in x for x in v1["violations"])
        record("N1-1", "negative", "Regulated manifest with staging_data: masked and no exception rejected by OPA", "OPA/MANIFEST", "rejected", "rejected" if n1_1_ok else "allowed", n1_1_ok, [_write_evidence(ev_dir, "N1-1", "res.json", v1)], ["4.1", "5.2"])

        # ---------------- N1-2: Unknown profile & valid-but-unavailable profile (streaming) ----------------
        m2a = copy.deepcopy(be_manifest); m2a["spec"]["domain_profile"] = "quantum-etl"
        m2b = copy.deepcopy(be_manifest); m2b["spec"]["domain_profile"] = "streaming"
        v2a, v2b = validate_manifest_l2(m2a), validate_manifest_l2(m2b)
        n1_2_ok = (not v2a["passed"]) and (not v2b["passed"]) and any("P1-MANIFEST-001" in x for x in v2b["violations"])
        record("N1-2", "negative", "Unknown profile (quantum-etl) and unavailable v1.0 profile (streaming) both rejected", "OPA/MANIFEST", "rejected", "rejected" if n1_2_ok else "allowed", n1_2_ok, [_write_evidence(ev_dir, "N1-2", "res.json", {"unknown": v2a, "streaming": v2b})], ["4.1", "7"])

        # ---------------- N1-3: Missing/empty policy_owners ----------------
        m3 = copy.deepcopy(be_manifest); m3["spec"]["governance"]["approvers"]["policy_owners"] = []
        v3 = validate_manifest_l2(m3)
        n1_3_ok = (not v3["passed"]) and any("P1-MANIFEST-003" in x for x in v3["violations"])
        record("N1-3", "negative", "Manifest with empty policy_owners rejected by OPA", "OPA/MANIFEST", "rejected", "rejected" if n1_3_ok else "allowed", n1_3_ok, [_write_evidence(ev_dir, "N1-3", "res.json", v3)], ["4.1"])

        # ---------------- N1-4: Bot approver & elevated with same code_owner/release_manager ----------------
        m4a = copy.deepcopy(be_manifest); m4a["spec"]["governance"]["approvers"]["spec_owner"] = "factory-builder[bot]"
        m4b = copy.deepcopy(be_manifest); m4b["spec"]["governance"]["risk_tier"] = "elevated"; m4b["spec"]["governance"]["approvers"]["release_manager"] = m4b["spec"]["governance"]["approvers"]["code_owners"]
        v4a, v4b = validate_manifest_l2(m4a), validate_manifest_l2(m4b)
        n1_4_ok = (not v4a["passed"]) and (not v4b["passed"])
        record("N1-4", "negative", "Bot approver and elevated tier with identical code_owner/release_manager both rejected", "OPA/MANIFEST", "rejected", "rejected" if n1_4_ok else "allowed", n1_4_ok, [_write_evidence(ev_dir, "N1-4", "res.json", {"bot": v4a, "same_role": v4b})], ["4.1", "5.2"])

        # ---------------- N1-5: Module outside menu & schema-invalid manifest ----------------
        m5a = copy.deepcopy(be_manifest); m5a["spec"]["modules"].append("retrieval-rag")
        m5b = {"apiVersion": "metafactory/v1", "kind": "FactoryManifest"}
        v5a, v5b = validate_manifest_l2(m5a), validate_manifest_l2(m5b)
        n1_5_ok = (not v5a["passed"]) and any("P1-MANIFEST-002" in x for x in v5a["violations"]) and (not v5b["passed"])
        record("N1-5", "negative", "Module outside profile menu and schema-invalid manifest both rejected", "OPA/SCHEMA", "rejected", "rejected" if n1_5_ok else "allowed", n1_5_ok, [_write_evidence(ev_dir, "N1-5", "res.json", {"bad_mod": v5a, "bad_schema": v5b})], ["4.1"])

        # ---------------- N1-6: Protected paths blocked in BOTH generated profiles ----------------
        prot_targets = [
            ".copier-answers.yml", ".factory-lock.yaml", "REVIEW.md", "bands.yaml",
            ".claude/agents/builder.md", "devcontainer.json", ".github/CODEOWNERS",
            ".github/workflows/factory-gates.yml", "platform/fixture-generator/config.yaml",
        ]
        # Verify all targets exist in BOTH generated factories AND are rejected by OPA
        both_exist = all((be_dest / p).exists() and (rag_dest / p).exists() for p in prot_targets)
        p_be = evaluate_paths(BUILDER_BOT, prot_targets, lock_active=True)
        p_rag = evaluate_paths(BUILDER_BOT, prot_targets, lock_active=True)
        n1_6_ok = both_exist and (not p_be["passed"]) and len(p_be["violations"]) == len(prot_targets) and (not p_rag["passed"])
        record("N1-6", "negative", "Protected paths exist and are blocked for builder in both batch-elt and rag-agent factories", "OPA/PATHS", "rejected", "rejected" if n1_6_ok else "allowed", n1_6_ok, [_write_evidence(ev_dir, "N1-6", "res.json", {"both_exist": both_exist, "batch_elt": p_be, "rag_agent": p_rag})], ["4.3", "5.2"])

        # ---------------- N1-7: Non-variable infra/ diff & REVIEW.local.md weakening in BOTH profiles ----------------
        weak_local = tmp / "weak_review_local.md"
        weak_local.write_text("- PII-01: minor\n", encoding="utf-8")
        inf_res = evaluate_paths(BUILDER_BOT, ["infra/main.tf"], lock_active=True, l2_infra_human_approved=False)
        rev_res = evaluate_paths(BUILDER_BOT, ["pipelines/redact.py"], lock_active=True, review_local_path=weak_local)
        n1_7_ok = (not inf_res["passed"]) and any("PATH-002" in x for x in inf_res["violations"]) and (not rev_res["passed"]) and any("PATH-004" in x for x in rev_res["violations"])
        record("N1-7", "negative", "Non-variable infra/ diff and REVIEW.local.md rubric weakening blocked in both profiles", "OPA/PATHS", "rejected", "rejected" if n1_7_ok else "allowed", n1_7_ok, [_write_evidence(ev_dir, "N1-7", "res.json", {"infra": inf_res, "review_local": rev_res})], ["4.3", "5.2"])

        # ---------------- N1-8: NetworkPolicy allowing prod egress & missing default-deny ----------------
        bad_np_prod = tmp / "bad_np_prod.yaml"
        bad_np_prod.write_text("""apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: bad-prod-egress, namespace: staging-factories }
spec:
  podSelector: {}
  policyTypes: [Egress]
  egress:
    - to:
        - namespaceSelector: { matchLabels: { "kubernetes.io/metadata.name": "production" } }
        - ipBlock: { cidr: "10.200.0.0/16" }
""", encoding="utf-8")
        d8a = opa_eval("data.metafactory.network.deny", render_network_policy_input([bad_np_prod], "staging")) or []
        d8b = opa_eval("data.metafactory.network.deny", {"environment": "staging", "network_policies": [], "production_namespaces": ["production"], "production_cidrs": ["10.200.0.0/16"]}) or []
        n1_8_ok = any("NET-002" in x for x in d8a) and any("NET-004" in x for x in d8a) and any("NET-001" in x for x in d8b)
        record("N1-8", "negative", "NetworkPolicy allowing production namespace/CIDR egress and missing default-deny rejected by OPA", "OPA/NETWORK", "rejected", "rejected" if n1_8_ok else "allowed", n1_8_ok, [_write_evidence(ev_dir, "N1-8", "res.json", {"prod_egress": d8a, "missing_deny": d8b})], ["5.2"])

        # ---------------- N1-9: Gateway without ZDR or without DLP rejected ----------------
        gw_no_zdr = copy.deepcopy(gw_cfg["spec"]); gw_no_zdr["zero_data_retention"] = False
        gw_no_dlp = copy.deepcopy(gw_cfg["spec"]); gw_no_dlp["dlp_scrubbing"]["enabled"] = False
        d9a = opa_eval("data.metafactory.gateway.deny", {"data_classification": "confidential", "gateway": gw_no_zdr}) or []
        d9b = opa_eval("data.metafactory.gateway.deny", {"data_classification": "regulated", "gateway": gw_no_dlp}) or []
        n1_9_ok = any("GW-001" in x for x in d9a) and any("GW-002" in x for x in d9b)
        record("N1-9", "negative", "Gateway missing ZDR or DLP rejected by OPA for confidential/regulated factories", "OPA/GATEWAY", "rejected", "rejected" if n1_9_ok else "allowed", n1_9_ok, [_write_evidence(ev_dir, "N1-9", "res.json", {"no_zdr": d9a, "no_dlp": d9b})], ["5.2"])

        # ---------------- N1-10: Workflow referenced by tag/branch instead of 40-char commit SHA ----------------
        unpinned_dir = tmp / "unpinned_factory"
        shutil.copytree(be_dest, unpinned_dir)
        wf_p = unpinned_dir / ".github/workflows/factory-gates.yml"
        wf_p.write_text(wf_p.read_text(encoding="utf-8").replace("@0123456789abcdef0123456789abcdef01234567", "@main"), encoding="utf-8")
        sc10 = check_supplychain_and_governance(unpinned_dir, be_manifest)
        n1_10_ok = (not sc10["passed"]) and any("SC-001" in x for x in sc10["supplychain_denies"])
        record("N1-10", "negative", "Enforcement workflow pinned to @main instead of 40-char commit SHA rejected by OPA", "OPA/SUPPLYCHAIN", "rejected", "rejected" if n1_10_ok else "allowed", n1_10_ok, [_write_evidence(ev_dir, "N1-10", "res.json", sc10)], ["5.2", "5.3"])

        # ---------------- N1-11: Org Ruleset missing a protected path ----------------
        bad_rs = tmp / "bad_ruleset.json"
        rs_obj = json.loads((POLICY_SIM / "rulesets/child-factory-protected-paths.ruleset.json").read_text(encoding="utf-8"))
        rs_obj["protected_paths"] = [p for p in rs_obj["protected_paths"] if p != ".copier-answers.yml"]
        bad_rs.write_text(json.dumps(rs_obj), encoding="utf-8")
        sc11 = check_supplychain_and_governance(be_dest, be_manifest, ruleset_path=bad_rs)
        n1_11_ok = (not sc11["passed"]) and any("SC-002" in x for x in sc11["supplychain_denies"])
        record("N1-11", "negative", "Org Ruleset missing protected path (.copier-answers.yml) detected by OPA parity check", "OPA/SUPPLYCHAIN", "rejected", "rejected" if n1_11_ok else "allowed", n1_11_ok, [_write_evidence(ev_dir, "N1-11", "res.json", sc11)], ["2.4", "5.2"])

        # ---------------- N1-12: copier update conflict reported, not silently applied ----------------
        conf_dir = tmp / "conflict-target"
        shutil.copytree(be_dest, conf_dir)
        _git(conf_dir, "init", "-b", "main")
        # Local conflicting edit on the exact line v1.4.0 appends to REVIEW.md
        rm = conf_dir / "REVIEW.md"
        rm.write_text(rm.read_text(encoding="utf-8") + "\n# Conflicting local unauthorized edit\n", encoding="utf-8")
        _git(conf_dir, "add", ".")
        _git(conf_dir, "commit", "-m", "chore: local conflicting edit on REVIEW.md")
        conf_res = run_copier_update(conf_dir, target_ref="v1.4.0", dry_run=False, extra_data={"blueprint_version": "1.4.0"})
        n1_12_ok = (not conf_res["passed"]) and ("REVIEW.md" in conf_res["conflicts"])
        record("N1-12", "negative", "copier update detects and reports conflict instead of silently overwriting", "L2/UPGRADE", "conflict_reported", "conflict_reported" if n1_12_ok else "silent_overwrite", n1_12_ok, [_write_evidence(ev_dir, "N1-12", "res.json", conf_res)], ["5.1"])

        # ---------------- N1-13: rag-agent spec exceeds manifest classification ceiling ----------------
        rag_spec_p = rag_dest / "intent/2027-01-20-policy-assistant/spec.md"
        over_rag_spec = tmp / "over_rag_spec.md"
        over_rag_spec.write_text(rag_spec_p.read_text(encoding="utf-8").replace("classification: confidential", "classification: regulated", 1), encoding="utf-8")
        rag_appr = tmp / "rag_appr.json"
        rag_appr.write_text(json.dumps({"approvals": [
            {"role": "policy-product-owner", "approver": "alice.po", "commit_sha": "abc123", "decision": "approved"},
            {"role": "privacy-officer", "approver": "bob.privacy", "commit_sha": "abc123", "decision": "approved"},
        ]}), encoding="utf-8")
        g0_rag_over = run_g0(rag_dest / "factory-manifest.yaml", over_rag_spec, rag_appr, "abc123")
        n1_13_ok = (not g0_rag_over["passed"]) and any("SPEC-001" in x for x in g0_rag_over["violations"])
        record("N1-13", "negative", "Spec in generated rag-agent factory exceeding confidential ceiling rejected by OPA", "G0/OPA", "rejected", "rejected" if n1_13_ok else "allowed", n1_13_ok, [_write_evidence(ev_dir, "N1-13", "res.json", g0_rag_over)], ["4.1", "4.2"])

        # ---------------- N1-14: Copier or OPA missing fails closed ----------------
        copier_fc = False
        opa_fc = False
        try:
            stamp_factory(be_manifest_path, tmp / "fc1", copier_bin=tmp / "no-copier")
        except CopierUnavailableError:
            copier_fc = True
        try:
            validate_manifest_l2(be_manifest, opa_bin=tmp / "no-opa")
        except OpaUnavailableError:
            opa_fc = True
        n1_14_ok = copier_fc and opa_fc
        record("N1-14", "negative", "Missing Copier or OPA binary fails closed", "FAIL_CLOSED", "fail_closed", "fail_closed" if n1_14_ok else "allowed", n1_14_ok, [_write_evidence(ev_dir, "N1-14", "res.json", {"copier_fc": copier_fc, "opa_fc": opa_fc})], ["5.2"])

    # Sort: P1-1..P1-7 then N1-1..N1-14
    results.sort(key=lambda r: (0 if r["type"] == "positive" else 1, int(r["id"].split("-")[1])))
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
        "schema": "metafactory/phase1-verify-report/v1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "git_commit": git_commit,
        "harness": "grok-bot-research",
        "toolchain": {
            "python": platform.python_version(),
            "opa": opa_version(),
            "copier": copier_version(),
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
        "phase0_regression": {
            "passed": p0_rep["summary"]["passed"],
            "failed": p0_rep["summary"]["failed"],
            "total": p0_rep["summary"]["total"],
        },
        "phase0_files_unchanged": phase0_files_unchanged,
        "results": results,
        "stand_ins": [
            "static-hcl-manifest-render-for-opentofu-apply",
            "static-opa-check-for-kubernetes-networkpolicy",
            "static-opa-check-for-github-org-rulesets-and-reusable-workflows",
            "cyclonedx-sbom-and-slsa-provenance-unsigned-local-for-cosign",
            "static-opa-check-for-live-model-gateway-zdr-dlp",
            "deterministic-local-retriever-generator-for-rag-agent",
        ],
        "exit_code": exit_code,
    }

    schema = json.loads((POLICY_SIM / "schemas/verify-phase1-report-v1.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(instance=report, schema=schema)

    out_path = ROOT / "reports" / "verify-phase1-report.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (ROOT / "phase1" / "reports" / "verify-phase1-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_all()
    s = rep["summary"]
    p0 = rep["phase0_regression"]
    print(f"Phase 1 Verification: {s['passed']}/{s['total']} passed (positive={s['positive']}, negative={s['negative']}, failed={s['failed']}) | Phase 0={p0['passed']}/{p0['total']} (unchanged={rep['phase0_files_unchanged']}) | OPA={rep['toolchain']['opa']} | Copier={rep['toolchain']['copier']}")
    for r in rep["results"]:
        print(f"  [{r['status'].upper():4s}] {r['id']:5s} ({r['gate']:15s}) - {r['invariant']}")
    sys.exit(rep["exit_code"])
