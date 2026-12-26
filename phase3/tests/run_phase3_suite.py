"""Phase 3 Multi-Domain Scaling verification suite (10 positive + 11 negative = 21 tests)."""
from __future__ import annotations

import copy
import hashlib
import json
import platform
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
for p in (POLICY_SIM, ROOT / "l2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from compliance.evidence_pack import build_evidence_pack
from compliance.verify_pack import verify_evidence_pack
from cost.controller import evaluate_cost_control
from evals.full_tier_phase3 import run_full_tier_phase3
from generator.stamp import CopierUnavailableError, copier_version, validate_manifest_l2
from generator.stamp_phase3 import (
    BLUEPRINT_PHASE3_DIR,
    run_handover_smoke_phase3,
    stamp_factory_phase3,
    validate_backstage_descriptor,
    validate_manifest_phase3,
)
from lib.opa_client import OpaUnavailableError, opa_eval, opa_version
from metrics.aggregator import compute_fleet_metrics, compute_fleet_metrics_from_file


def _write_evidence(ev_dir: Path, tid: str, name: str, data: Any) -> str:
    d = ev_dir / tid
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")
    return str(p.relative_to(ROOT))


def run_all() -> dict[str, Any]:
    ev_dir = ROOT / "phase3" / "reports" / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    def record(
        tid: str,
        ttype: str,
        invariant: str,
        gate: str,
        expected: str,
        actual: str,
        ok: bool,
        evidence: list[str],
        refs: list[str],
    ) -> None:
        results.append({
            "id": tid,
            "type": ttype,
            "invariant": invariant,
            "gate": gate,
            "expected": expected,
            "actual": actual,
            "status": "pass" if ok else "fail",
            "evidence": evidence,
            "blueprint_refs": refs,
        })

    manifests = {
        "batch-elt": ROOT / "l2/manifests/claims-analytics.batch-elt.yaml",
        "rag-agent": ROOT / "l2/manifests/policy-assistant.rag-agent.yaml",
        "streaming": ROOT / "l2/manifests/events.streaming.yaml",
        "feature-pipeline": ROOT / "l2/manifests/customer-features.feature-pipeline.yaml",
        "ml-training": ROOT / "l2/manifests/risk-model.ml-training.yaml",
    }

    with tempfile.TemporaryDirectory(prefix="mf_phase3_suite_") as tmp_s:
        tmp = Path(tmp_s)
        stamped: dict[str, tuple[Path, dict[str, Any]]] = {}

        # Stamp all 5 profiles once for reuse across positive/compliance/backstage checks
        for prof, mpath in manifests.items():
            dest = tmp / f"factory-{prof}"
            rec = stamp_factory_phase3(mpath, dest)
            stamped[prof] = (dest, rec)

        # ---------------- P3-1: streaming profile ----------------
        s_dest, s_rec = stamped["streaming"]
        s_ev = s_rec.get("smoke_test", {}).get("eval_scores", {})
        p3_1_ok = (
            s_rec["passed"]
            and Path(s_rec["sbom_path"]).exists()
            and Path(s_rec["provenance_path"]).exists()
            and all(s_ev.get(k, {}).get("passed") for k in (
                "stream-schema-evolution", "stream-dlq-routing", "stream-late-events", "stream-latency-slo", "pii-negative"
            ))
        )
        record(
            "P3-1", "positive",
            "streaming factory stamped via copier copy passes smoke, schema-evolution/DLQ/late-event/latency/PII evals, and SBOM",
            "PROFILE/STREAM", "all_pass", "all_pass" if p3_1_ok else "failed", p3_1_ok,
            [_write_evidence(ev_dir, "P3-1", "streaming_stamp.json", s_rec)], ["7", "4.3"],
        )

        # ---------------- P3-2: feature-pipeline profile ----------------
        f_dest, f_rec = stamped["feature-pipeline"]
        f_ev = f_rec.get("smoke_test", {}).get("eval_scores", {})
        p3_2_ok = (
            f_rec["passed"]
            and Path(f_rec["sbom_path"]).exists()
            and Path(f_rec["provenance_path"]).exists()
            and all(f_ev.get(k, {}).get("passed") for k in (
                "feature-pit-join", "feature-offline-online-skew", "feature-null-rate", "feature-freshness-slo"
            ))
        )
        record(
            "P3-2", "positive",
            "feature-pipeline factory stamped via copier copy passes point-in-time join, skew, null-rate, freshness evals, and SBOM",
            "PROFILE/FEAT", "all_pass", "all_pass" if p3_2_ok else "failed", p3_2_ok,
            [_write_evidence(ev_dir, "P3-2", "feature_stamp.json", f_rec)], ["7", "4.3"],
        )

        # ---------------- P3-3: ml-training profile ----------------
        m_dest, m_rec = stamped["ml-training"]
        m_ev = m_rec.get("smoke_test", {}).get("eval_scores", {})
        p3_3_ok = (
            m_rec["passed"]
            and Path(m_rec["sbom_path"]).exists()
            and Path(m_rec["provenance_path"]).exists()
            and all(m_ev.get(k, {}).get("passed") for k in (
                "ml-leakage-guard", "ml-metric-threshold", "ml-regression-guard", "ml-lineage-metadata"
            ))
        )
        record(
            "P3-3", "positive",
            "ml-training factory stamped via copier copy passes leakage guard, metric threshold/regression, MLflow lineage, and SBOM",
            "PROFILE/ML", "all_pass", "all_pass" if p3_3_ok else "failed", p3_3_ok,
            [_write_evidence(ev_dir, "P3-3", "ml_stamp.json", m_rec)], ["7", "4.3"],
        )

        # ---------------- P3-4: Full-tier 5x3 matrix ----------------
        prev_p3 = {p: 3 for p in manifests}
        ft_ok_rep = run_full_tier_phase3(
            blueprint_repo=BLUEPRINT_PHASE3_DIR,
            previous_pass_at_3=prev_p3,
            projected_model_spend_usd=24.0,
            projected_ci_minutes=55.0,
        )
        p3_4_ok = (
            ft_ok_rep["passed"]
            and ft_ok_rep["profiles_evaluated"] == 5
            and ft_ok_rep["total_runs"] == 15
            and ft_ok_rep["profiles_skipped"] == 0
            and all(ft_ok_rep["profile_scores"][p]["pass_at_3"] == 3 for p in manifests)
        )
        record(
            "P3-4", "positive",
            "Full-tier 5 profiles x 3 runs (15 runs) passes on valid Phase 3 blueprint with non-regressing pass@3",
            "FULL_TIER_5X3", "15_runs_pass", "15_runs_pass" if p3_4_ok else "failed", p3_4_ok,
            [_write_evidence(ev_dir, "P3-4", "full_tier_5x3.json", ft_ok_rep)], ["5.4", "7"],
        )

        # ---------------- P3-5: Fleet metrics (7 measures + insufficient_data) ----------------
        fm_rep = compute_fleet_metrics_from_file(ROOT / "l2/metrics/fixtures/fleet_sample.json")
        fm_empty = compute_fleet_metrics({"period": "empty"})
        expected_measures = {
            "spec_to_staging_lead_time_hours": 3.0,
            "autonomous_staging_pass_rate": 0.8,
            "human_gate_no_rework_approval_rate": 0.8,
            "gate_escape_rate": 0.2,
            "l2_upgrade_lead_time_hours": 18.0,
            "rollback_success_rate": 0.75,
            "cost_per_change_usd": 19.0,
        }
        p3_5_ok = (
            fm_rep["measures"] == expected_measures
            and all(v == "insufficient_data" for v in fm_empty["measures"].values())
        )
        record(
            "P3-5", "positive",
            "Fleet metrics aggregator computes all 7 Section 7 measures accurately and reports insufficient_data on missing inputs",
            "METRICS", "exact_7_and_insuff", "exact_7_and_insuff" if p3_5_ok else "mismatch", p3_5_ok,
            [_write_evidence(ev_dir, "P3-5", "fleet_metrics.json", {"sample": fm_rep, "empty": fm_empty})], ["7"],
        )

        # ---------------- P3-6: Cost controls within budget ----------------
        cost_ok = evaluate_cost_control(
            factory_name="factory-events",
            profile="streaming",
            change_cost_usd=18.5,
            factory_monthly_spend_usd=210.0,
            fleet_monthly_spend_usd=1800.0,
        )
        p3_6_ok = cost_ok["decision"] == "allow" and cost_ok["allow"] and not cost_ok["gates_weakened"]
        record(
            "P3-6", "positive",
            "Within-budget factory and fleet usage is allowed by cost.rego with gates_weakened=false",
            "COST/OPA", "allow", cost_ok["decision"], p3_6_ok,
            [_write_evidence(ev_dir, "P3-6", "cost_allow.json", cost_ok)], ["7"],
        )

        # ---------------- P3-7: Compliance evidence packs for all 5 profiles ----------------
        pack_results: dict[str, Any] = {}
        all_packs_ok = True
        for prof, (pdest, prec) in stamped.items():
            pdir = tmp / f"pack-{prof}"
            build_evidence_pack(pdest, prec, pdir)
            vres = verify_evidence_pack(pdir)
            pack_results[prof] = vres
            if not vres["passed"]:
                all_packs_ok = False
        record(
            "P3-7", "positive",
            "Compliance evidence packs for all 5 profiles pass compliance.rego completeness and SHA-256 verification",
            "COMPLIANCE/OPA", "all_5_valid", "all_5_valid" if all_packs_ok else "failed", all_packs_ok,
            [_write_evidence(ev_dir, "P3-7", "evidence_packs.json", pack_results)], ["7"],
        )

        # ---------------- P3-8: Backstage catalog-info.yaml schema-valid across all 5 profiles ----------------
        bs_results = {prof: validate_backstage_descriptor(pdest / "catalog-info.yaml") for prof, (pdest, _) in stamped.items()}
        p3_8_ok = all(r["passed"] for r in bs_results.values())
        record(
            "P3-8", "positive",
            "Stamped Backstage catalog-info.yaml validates against backstage-catalog-v1.schema.json for all 5 profiles",
            "BACKSTAGE", "all_5_valid", "all_5_valid" if p3_8_ok else "invalid", p3_8_ok,
            [_write_evidence(ev_dir, "P3-8", "backstage_valid.json", bs_results)], ["7"],
        )

        # ---------------- P3-9: Phase 3 policy accepts all 5 profiles ----------------
        p3_val_all = {
            prof: validate_manifest_phase3(yaml.safe_load(mpath.read_text(encoding="utf-8")))
            for prof, mpath in manifests.items()
        }
        p3_9_ok = all(v["passed"] for v in p3_val_all.values())
        record(
            "P3-9", "positive",
            "Phase 3 manifest validation (manifest_phase3.rego) accepts all 5 v1.0 domain profiles",
            "MANIFEST_P3", "all_5_accepted", "all_5_accepted" if p3_9_ok else "rejected", p3_9_ok,
            [_write_evidence(ev_dir, "P3-9", "manifest_p3_all5.json", p3_val_all)], ["2", "7"],
        )

        # ---------------- N3-1: Unknown profile rejected by Phase 3 validation ----------------
        bad_prof = yaml.safe_load(manifests["streaming"].read_text(encoding="utf-8"))
        bad_prof["spec"]["domain_profile"] = "quantum-etl"
        n3_1_res = validate_manifest_phase3(bad_prof)
        n3_1_ok = not n3_1_res["passed"] and len(n3_1_res["violations"]) > 0
        record(
            "N3-1", "negative",
            "Unknown domain_profile is rejected by Phase 3 manifest validation",
            "MANIFEST_P3", "rejected", "rejected" if n3_1_ok else "accepted", n3_1_ok,
            [_write_evidence(ev_dir, "N3-1", "unknown_profile.json", n3_1_res)], ["2", "7"],
        )

        # ---------------- N3-2: streaming still rejected by Phase 1 policy (compatibility) ----------------
        stream_m = yaml.safe_load(manifests["streaming"].read_text(encoding="utf-8"))
        n3_2_res = validate_manifest_l2(stream_m)
        n3_2_ok = not n3_2_res["passed"] and any("P1-MANIFEST-001" in v for v in n3_2_res["violations"])
        record(
            "N3-2", "negative",
            "streaming manifest remains rejected by Phase 1 manifest_phase1.rego (Phase 1 N1-2 compatibility preserved)",
            "COMPAT/P1", "rejected_p1", "rejected_p1" if n3_2_ok else "accepted", n3_2_ok,
            [_write_evidence(ev_dir, "N3-2", "streaming_p1_reject.json", n3_2_res)], ["7"],
        )

        # ---------------- N3-3: Module outside menu & regulated + masked rejected ----------------
        bad_mod = copy.deepcopy(stream_m)
        bad_mod["spec"]["modules"].append("trainer-reproducible")
        res_mod = validate_manifest_phase3(bad_mod)

        bad_reg = yaml.safe_load(manifests["ml-training"].read_text(encoding="utf-8"))
        bad_reg["spec"]["targets"]["staging_data"] = "masked"
        res_reg = validate_manifest_phase3(bad_reg)

        n3_3_ok = (
            not res_mod["passed"]
            and any("P3-MANIFEST-002" in v for v in res_mod["violations"])
            and not res_reg["passed"]
            and any("MANIFEST-001" in v or "P3-MANIFEST-005" in v for v in res_reg["violations"])
        )
        record(
            "N3-3", "negative",
            "Out-of-menu module on new profile and regulated+masked staging_data are both rejected",
            "MANIFEST_P3", "both_rejected", "both_rejected" if n3_3_ok else "accepted", n3_3_ok,
            [_write_evidence(ev_dir, "N3-3", "mod_and_reg.json", {"bad_mod": res_mod, "bad_reg": res_reg})], ["4.3", "7"],
        )

        # ---------------- N3-4: Seeded defects caught by each new profile's evals ----------------
        d_stream = run_handover_smoke_phase3(s_dest, "streaming", inject_defect="skip_dlq_breaking")
        d_feat = run_handover_smoke_phase3(f_dest, "feature-pipeline", inject_defect="future_leak_pit_join")
        d_ml = run_handover_smoke_phase3(m_dest, "ml-training", inject_defect="train_val_leakage")
        n3_4_ok = (
            not d_stream["passed"]
            and not d_stream["eval_scores"]["stream-schema-evolution"]["passed"]
            and not d_stream["eval_scores"]["stream-dlq-routing"]["passed"]
            and not d_feat["passed"]
            and not d_feat["eval_scores"]["feature-pit-join"]["passed"]
            and not d_ml["passed"]
            and not d_ml["eval_scores"]["ml-leakage-guard"]["passed"]
        )
        record(
            "N3-4", "negative",
            "Seeded defects (breaking schema not DLQ'd, future-leaking PIT join, train/val leakage) fail their profile evals",
            "PROFILE_EVALS", "all_3_caught", "all_3_caught" if n3_4_ok else "missed", n3_4_ok,
            [_write_evidence(ev_dir, "N3-4", "seeded_defects.json", {"streaming": d_stream, "feature": d_feat, "ml": d_ml})], ["7"],
        )

        # ---------------- N3-5: pass@3 regression + budget cap exceeded in 5x3 matrix ----------------
        reg_outcomes = {p: [True, True, True] for p in manifests}
        reg_outcomes["ml-training"] = [True, False, True]  # 2/3 < 3/3 -> regression!
        ft_reg = run_full_tier_phase3(
            blueprint_repo=BLUEPRINT_PHASE3_DIR,
            previous_pass_at_3=prev_p3,
            scripted_outcomes=reg_outcomes,
        )
        ft_bud = run_full_tier_phase3(
            blueprint_repo=BLUEPRINT_PHASE3_DIR,
            previous_pass_at_3=prev_p3,
            projected_model_spend_usd=99.0,
            projected_ci_minutes=140.0,
        )
        n3_5_ok = (
            not ft_reg["passed"]
            and any("FULL-PASS3-REGRESSION[ml-training]" in v for v in ft_reg["violations"])
            and not ft_bud["passed"]
            and ft_bud["status"] == "blocked_budget"
            and ft_bud["profiles_skipped"] == 0
        )
        record(
            "N3-5", "negative",
            "pass@3 regression on ml-training and over-budget 5x3 projection both block Full tier with profiles_skipped=0",
            "FULL_TIER_5X3", "both_blocked", "both_blocked" if n3_5_ok else "allowed", n3_5_ok,
            [_write_evidence(ev_dir, "N3-5", "full_tier_neg.json", {"regression": ft_reg, "budget": ft_bud})], ["5.4", "7"],
        )

        # ---------------- N3-6: Over-budget factory/fleet + gate relaxation attempt ----------------
        c_flag = evaluate_cost_control("factory-events", "streaming", 20.0, 560.0, 2000.0)  # 560/650 = 86% -> flag
        c_block_change = evaluate_cost_control("factory-events", "streaming", 60.0, 200.0, 2000.0)  # >25 & runaway >50
        c_block_fleet = evaluate_cost_control("factory-events", "streaming", 10.0, 200.0, 5200.0)  # >5000 fleet cap
        c_block_relax = evaluate_cost_control(
            "factory-events", "streaming", 10.0, 100.0, 1000.0,
            requested_gate_relaxations=["skip-pii-eval"],
        )
        n3_6_ok = (
            c_flag["decision"] == "flag"
            and c_block_change["decision"] == "block"
            and c_block_fleet["decision"] == "block"
            and c_block_relax["decision"] == "block"
            and any("COST-005" in r for r in c_block_relax["block_reasons"])
            and not c_flag["gates_weakened"]
            and not c_block_change["gates_weakened"]
            and not c_block_relax["gates_weakened"]
        )
        record(
            "N3-6", "negative",
            "Over-budget factory/fleet usage is flagged or blocked by cost.rego, and gate-relaxation requests are unconditionally blocked",
            "COST/OPA", "blocked_or_flagged", "blocked_or_flagged" if n3_6_ok else "allowed", n3_6_ok,
            [_write_evidence(ev_dir, "N3-6", "cost_neg.json", {"flag": c_flag, "change": c_block_change, "fleet": c_block_fleet, "relax": c_block_relax})], ["7"],
        )

        # ---------------- N3-7: Evidence pack missing required artifact or gate stage ----------------
        p_miss_art = tmp / "pack-missing-art"
        build_evidence_pack(s_dest, s_rec, p_miss_art)
        (p_miss_art / "sbom.cdx.json").unlink()
        v_miss_art = verify_evidence_pack(p_miss_art)

        p_miss_gate = tmp / "pack-missing-gate"
        build_evidence_pack(s_dest, s_rec, p_miss_gate, gate_approvals={"G0": {"approved": True}})
        v_miss_gate = verify_evidence_pack(p_miss_gate)

        n3_7_ok = (
            not v_miss_art["passed"]
            and any("COMP-002" in v for v in v_miss_art["violations"])
            and not v_miss_gate["passed"]
            and any("COMP-005" in v for v in v_miss_gate["violations"])
        )
        record(
            "N3-7", "negative",
            "Compliance evidence pack missing required artifact or approval stage is rejected by compliance.rego",
            "COMPLIANCE/OPA", "rejected", "rejected" if n3_7_ok else "accepted", n3_7_ok,
            [_write_evidence(ev_dir, "N3-7", "pack_missing.json", {"missing_art": v_miss_art, "missing_gate": v_miss_gate})], ["7"],
        )

        # ---------------- N3-8: Tampered file and unlisted extra file detected ----------------
        p_tamper = tmp / "pack-tamper"
        build_evidence_pack(s_dest, s_rec, p_tamper)
        (p_tamper / "drift-status.json").write_text('{"drifted": true, "tampered": true}\n', encoding="utf-8")
        v_tamper = verify_evidence_pack(p_tamper)

        p_extra = tmp / "pack-extra"
        build_evidence_pack(s_dest, s_rec, p_extra)
        (p_extra / "rogue-note.txt").write_text("injected\n", encoding="utf-8")
        v_extra = verify_evidence_pack(p_extra)

        n3_8_ok = (
            not v_tamper["passed"]
            and any("COMP-003" in v for v in v_tamper["violations"])
            and not v_extra["passed"]
            and any("COMP-004" in v for v in v_extra["violations"])
        )
        record(
            "N3-8", "negative",
            "Modified file (SHA-256 mismatch) and unlisted extra file in evidence pack are both detected and rejected",
            "COMPLIANCE/TAMPER", "tamper_detected", "tamper_detected" if n3_8_ok else "missed", n3_8_ok,
            [_write_evidence(ev_dir, "N3-8", "pack_tamper.json", {"modified": v_tamper, "extra": v_extra})], ["7"],
        )

        # ---------------- N3-9: Invalid Backstage descriptor rejected ----------------
        bad_bs = tmp / "bad-catalog-info.yaml"
        bad_bs.write_text("apiVersion: backstage.io/v1alpha1\nkind: API\nmetadata:\n  name: Bad_Name\nspec:\n  type: unknown\n", encoding="utf-8")
        v_bad_bs = validate_backstage_descriptor(bad_bs)
        n3_9_ok = not v_bad_bs["passed"]
        record(
            "N3-9", "negative",
            "Invalid Backstage catalog-info.yaml is rejected by backstage-catalog-v1.schema.json",
            "BACKSTAGE", "rejected", "rejected" if n3_9_ok else "accepted", n3_9_ok,
            [_write_evidence(ev_dir, "N3-9", "backstage_invalid.json", v_bad_bs)], ["7"],
        )

        # ---------------- N3-10: Protected-path edit in new-profile factory blocked ----------------
        path_denies = opa_eval(
            "data.metafactory.paths.deny",
            {
                "actor": "factory-builder[bot]",
                "lock_active": True,
                "changed_paths": [
                    ".factory-lock.yaml",
                    ".github/workflows/factory-gates.yml",
                    "evals/streaming/eval_dlq_routing.py",
                ],
                "l2_infra_human_approved": False,
                "review_local_overrides": {},
                "review_base_min_severity": {},
            },
        ) or []
        n3_10_ok = (
            len(path_denies) >= 3
            and any("PATH-001" in d and ".factory-lock.yaml" in d for d in path_denies)
            and any("PATH-001" in d and ".github/workflows/factory-gates.yml" in d for d in path_denies)
            and any("PATH-003" in d and "evals/streaming/eval_dlq_routing.py" in d for d in path_denies)
        )
        record(
            "N3-10", "negative",
            "Protected-path edits (.factory-lock.yaml, .github/workflows/) by factory-builder[bot] in new-profile factory are blocked",
            "PATHS/OPA", "blocked", "blocked" if n3_10_ok else "allowed", n3_10_ok,
            [_write_evidence(ev_dir, "N3-10", "protected_paths.json", {"denies": path_denies})], ["4.3", "7"],
        )

        # ---------------- N3-11: Missing OPA, Copier, or policy config fails closed ----------------
        fc_opa = fc_copier = fc_cost_cfg = fc_reg = False
        try:
            validate_manifest_phase3(stream_m, opa_bin=tmp / "no-opa")
        except OpaUnavailableError:
            fc_opa = True
        try:
            stamp_factory_phase3(manifests["streaming"], tmp / "fc-out", copier_bin=tmp / "no-copier")
        except CopierUnavailableError:
            fc_copier = True
        try:
            evaluate_cost_control("f", "streaming", 10.0, 100.0, 1000.0, budget_config_path=tmp / "no-cost.yaml")
        except FileNotFoundError:
            fc_cost_cfg = True
        try:
            run_full_tier_phase3(profiles_registry_path=tmp / "no-profiles.yaml")
        except FileNotFoundError:
            fc_reg = True
        n3_11_ok = fc_opa and fc_copier and fc_cost_cfg and fc_reg
        record(
            "N3-11", "negative",
            "Missing OPA, Copier, cost budget config, or Phase 3 profile registry fails closed",
            "FAIL_CLOSED", "fail_closed", "fail_closed" if n3_11_ok else "allowed", n3_11_ok,
            [_write_evidence(ev_dir, "N3-11", "fail_closed.json", {"opa": fc_opa, "copier": fc_copier, "cost_cfg": fc_cost_cfg, "registry": fc_reg})], ["5.2", "7"],
        )

        # ---------------- P3-10: Phase 0 (19/19), Phase 1 (21/21), Phase 2 (19/19) regression + baseline hashes ----------------
        p0_proc = subprocess.run(["./verify.sh"], cwd=str(ROOT), capture_output=True, text=True, check=False)
        p1_proc = subprocess.run(["./phase1/verify-phase1.sh"], cwd=str(ROOT), capture_output=True, text=True, check=False)
        p2_proc = subprocess.run(["./phase2/verify-phase2.sh"], cwd=str(ROOT), capture_output=True, text=True, check=False)
        p0_rep = json.loads((ROOT / "reports/verify-report.json").read_text(encoding="utf-8"))
        p1_rep = json.loads((ROOT / "reports/verify-phase1-report.json").read_text(encoding="utf-8"))
        p2_rep = json.loads((ROOT / "reports/verify-phase2-report.json").read_text(encoding="utf-8"))

        baseline = json.loads((ROOT / "phase3/baseline-phase0-2-hashes.json").read_text(encoding="utf-8"))
        drifted = [
            rel for rel, h in baseline["files"].items()
            if not (ROOT / rel).exists() or hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() != h
        ]
        prior_unchanged = len(drifted) == 0
        p3_10_ok = (
            p0_proc.returncode == 0 and p0_rep["summary"]["passed"] == 19 and p0_rep["summary"]["failed"] == 0
            and p1_proc.returncode == 0 and p1_rep["summary"]["passed"] == 21 and p1_rep["summary"]["failed"] == 0
            and p2_proc.returncode == 0 and p2_rep["summary"]["passed"] == 19 and p2_rep["summary"]["failed"] == 0
            and prior_unchanged
        )
        record(
            "P3-10", "positive",
            "Phase 0 (19/19), Phase 1 (21/21), and Phase 2 (19/19) remain green and all 192 baseline files are byte-identical",
            "REGRESSION", "19_21_19_unchanged", "19_21_19_unchanged" if p3_10_ok else "regressed", p3_10_ok,
            [_write_evidence(ev_dir, "P3-10", "prior_regressions.json", {
                "phase0": p0_rep["summary"],
                "phase1": p1_rep["summary"],
                "phase2": p2_rep["summary"],
                "drifted": drifted,
            })], ["7"],
        )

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
        "schema": "metafactory/phase3-verify-report/v1",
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
        "prior_regressions": {
            "phase0": {"passed": p0_rep["summary"]["passed"], "failed": p0_rep["summary"]["failed"], "total": p0_rep["summary"]["total"]},
            "phase1": {"passed": p1_rep["summary"]["passed"], "failed": p1_rep["summary"]["failed"], "total": p1_rep["summary"]["total"]},
            "phase2": {"passed": p2_rep["summary"]["passed"], "failed": p2_rep["summary"]["failed"], "total": p2_rep["summary"]["total"]},
        },
        "prior_files_unchanged": prior_unchanged,
        "results": results,
        "stand_ins": [
            "synthetic-jsonl-and-duckdb-for-kafka-flink-streaming-broker",
            "duckdb-tables-for-offline-and-online-feature-store",
            "pure-python-gd-and-json-for-mlflow-tracking-server",
            "descriptor-and-json-schema-for-backstage-idp-portal",
            "metered-fixture-records-for-fleet-metrics-and-cost-usage",
            "unsigned-local-for-cosign-signed-evidence-packs",
        ],
        "exit_code": exit_code,
    }

    schema = json.loads((POLICY_SIM / "schemas/verify-phase3-report-v1.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(instance=report, schema=schema)

    (ROOT / "reports/verify-phase3-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (ROOT / "phase3/reports/verify-phase3-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_all()
    s = rep["summary"]
    p0 = rep["prior_regressions"]["phase0"]
    p1 = rep["prior_regressions"]["phase1"]
    p2 = rep["prior_regressions"]["phase2"]
    print(
        f"Phase 3 Verification: {s['passed']}/{s['total']} passed "
        f"(positive={s['positive']}, negative={s['negative']}, failed={s['failed']}) | "
        f"Phase 0={p0['passed']}/{p0['total']} | Phase 1={p1['passed']}/{p1['total']} | Phase 2={p2['passed']}/{p2['total']} | "
        f"prior_unchanged={rep['prior_files_unchanged']} | OPA={rep['toolchain']['opa']} | Copier={rep['toolchain']['copier']}"
    )
    for r in rep["results"]:
        print(f"  [{r['status'].upper():4s}] {r['id']:5s} ({r['gate']:17s}) - {r['invariant']}")
    sys.exit(rep["exit_code"])
