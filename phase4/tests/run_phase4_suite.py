"""Phase 4 Production Hardening verification suite (8 positive + 10 negative = 18 tests)."""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
POLICY_SIM = ROOT / "policy-sim"
for p in (ROOT, POLICY_SIM, ROOT / "l2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from generator.stamp import copier_version
from lib.opa_client import OpaUnavailableError, opa_eval, opa_version
from phase4.gateway.gateway_server import AtomicBudgetLedger, UnixModelGatewayServer, post_unix_json
from phase4.hardening.ast_ac_checker import verify_ac_coverage
from phase4.hardening.path_guard_hardened import check_write_paths, validate_repo_path
from phase4.hardening.review_grader_hardened import grade_review
from phase4.hardening.strict_yaml import DuplicateKeyError, load_strict_yaml
from phase4.maintain.maintain_calendar import evaluate_metric_point, load_business_calendar


def _write_evidence(ev_dir: Path, tid: str, name: str, data: Any) -> str:
    d = ev_dir / tid
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")
    return str(p.relative_to(ROOT))


def run_all() -> dict[str, Any]:
    ev_dir = ROOT / "phase4/reports/evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    def record(tid: str, ttype: str, invariant: str, gate: str, expected: str, actual: str, ok: bool, ev: list[str]) -> None:
        results.append({
            "id": tid, "type": ttype, "invariant": invariant, "gate": gate,
            "expected": expected, "actual": actual, "status": "pass" if ok else "fail", "evidence": ev,
        })

    # ---------------- P4-1: Strict YAML clean document ----------------
    clean_doc = load_strict_yaml("spec:\n  risk_tier: standard\n  nested:\n    a: 1\n    b: 2\n")
    p4_1_ok = clean_doc == {"spec": {"risk_tier": "standard", "nested": {"a": 1, "b": 2}}}
    record("P4-1", "positive", "Strict YAML loader parses clean nested YAML accurately", "STRICT_YAML", "parsed", "parsed" if p4_1_ok else "err", p4_1_ok, [_write_evidence(ev_dir, "P4-1", "clean_yaml.json", clean_doc)])

    # ---------------- N4-1: Strict YAML rejects duplicate keys (top & nested) ----------------
    dup_top = dup_nested = False
    try:
        load_strict_yaml("a: 1\na: 2\n")
    except DuplicateKeyError:
        dup_top = True
    try:
        load_strict_yaml("outer:\n  items:\n    - key: 1\n      key: 2\n")
    except DuplicateKeyError:
        dup_nested = True
    n4_1_ok = dup_top and dup_nested
    record("N4-1", "negative", "Strict YAML loader rejects duplicate keys at both top-level and nested mappings", "STRICT_YAML", "rejected", "rejected" if n4_1_ok else "accepted", n4_1_ok, [_write_evidence(ev_dir, "N4-1", "dup_keys.json", {"dup_top": dup_top, "dup_nested": dup_nested})])

    # ---------------- P4-2: Hardened path guard allows clean scoped writes ----------------
    protected = [".factory-lock.yaml", ".github/**", ".claude/**", "evals/**", "contracts/**"]
    allowed = ["pipelines/streaming/**"]
    pg_ok = check_write_paths(["pipelines/streaming/run.py"], allowed, protected)
    p4_2_ok = bool(pg_ok["allowed"])
    record("P4-2", "positive", "Hardened path guard allows clean scoped path inside allowed_paths", "PATH_HARD", "allowed", "allowed" if p4_2_ok else "blocked", p4_2_ok, [_write_evidence(ev_dir, "P4-2", "path_ok.json", pg_ok)])

    # ---------------- N4-2: Hardened path guard blocks NFKC, case, control-char, null-byte, traversal, .git ----------------
    attacks = [
        ".GITHUB/workflows/ci.yml",          # mixed-case protected
        "\uff0egit/config",                 # Unicode fullwidth dot '.git' lookalike (NFKC -> .git)
        ".GIT/HEAD",                         # uppercase .git
        "pipelines/streaming/..\x00bad.py",  # null byte
        "pipelines/streaming/foo\u200b.py", # invisible Unicode Cf char
        "pipelines/streaming/../../.factory-lock.yaml",  # traversal
        "\uff25vals/test.py",               # fullwidth E -> evals/
    ]
    attack_results = {a: check_write_paths([a], allowed, protected) for a in attacks}
    n4_2_ok = all(not r["allowed"] and len(r["violations"]) > 0 for r in attack_results.values())
    record("N4-2", "negative", "Hardened path guard blocks mixed-case, NFKC lookalikes, null bytes, control/invisible chars, traversal, and .git", "PATH_HARD", "all_7_blocked", "all_7_blocked" if n4_2_ok else "escaped", n4_2_ok, [_write_evidence(ev_dir, "N4-2", "path_attacks.json", attack_results)])

    # ---------------- P4-3: AST AC checker maps all required AC-NN without executing code ----------------
    good_src = "raise RuntimeError('must never execute')\ndef test_ac01_happy(): pass\nclass TestSuite:\n    async def test_ac02_async(self): pass\n"
    ast_ok = verify_ac_coverage(["AC-01", "AC-02"], {"evals/test_demo.py": good_src})
    p4_3_ok = ast_ok["passed"] and len(ast_ok["missing_acs"]) == 0
    record("P4-3", "positive", "AST AC checker maps every required AC-NN to real test_acNN functions without executing untrusted code", "AST_AC", "all_mapped", "all_mapped" if p4_3_ok else "failed", p4_3_ok, [_write_evidence(ev_dir, "P4-3", "ast_ok.json", ast_ok)])

    # ---------------- N4-3: AST AC checker catches missing AC-NN and syntax errors ----------------
    ast_miss = verify_ac_coverage(["AC-01", "AC-02", "AC-03"], {"evals/test_demo.py": "def test_ac01_only(): pass\n"})
    ast_syn = verify_ac_coverage(["AC-01"], {"evals/broken.py": "def test_ac01(:"})
    n4_3_ok = (not ast_miss["passed"] and ast_miss["missing_acs"] == ["AC-02", "AC-03"]) and (not ast_syn["passed"] and len(ast_syn["syntax_errors"]) == 1)
    record("N4-3", "negative", "AST AC checker rejects missing test_acNN functions and syntax-broken test files", "AST_AC", "rejected", "rejected" if n4_3_ok else "accepted", n4_3_ok, [_write_evidence(ev_dir, "N4-3", "ast_neg.json", {"miss": ast_miss, "syn": ast_syn})])

    # ---------------- P4-4: Fail-closed review grader passes complete clean review ----------------
    rubric = {"pii-leak": "blocker", "style-nit": "minor", "missing-test": "major"}
    rev_ok = grade_review(
        {"files_reviewed": ["pipelines/a.py", "pipelines/b.py"], "findings": [{"type": "style-nit", "severity": "minor", "file": "pipelines/a.py", "line": 10}]},
        rubric,
        ["pipelines/a.py", "pipelines/b.py"],
    )
    p4_4_ok = rev_ok["passed"]
    record("P4-4", "positive", "Fail-closed review grader passes complete review with non-blocking known findings", "REVIEW_HARD", "passed", "passed" if p4_4_ok else "blocked", p4_4_ok, [_write_evidence(ev_dir, "P4-4", "review_ok.json", rev_ok)])

    # ---------------- N4-4: Unknown finding type forced to blocker ----------------
    rev_unk = grade_review(
        {"files_reviewed": ["pipelines/a.py"], "findings": [{"type": "brand-new-vuln", "severity": "minor", "file": "pipelines/a.py", "line": 5}]},
        rubric,
        ["pipelines/a.py"],
    )
    n4_4_ok = (not rev_unk["passed"]) and rev_unk["graded_findings"][0]["effective_severity"] == "blocker"
    record("N4-4", "negative", "Fail-closed review grader promotes unknown finding type to blocker even if reported as minor", "REVIEW_HARD", "blocked", "blocked" if n4_4_ok else "passed", n4_4_ok, [_write_evidence(ev_dir, "N4-4", "review_unknown.json", rev_unk)])

    # ---------------- N4-5: Review omitting changed file from files_reviewed is rejected ----------------
    rev_omit = grade_review(
        {"files_reviewed": ["pipelines/a.py"], "findings": []},
        rubric,
        ["pipelines/a.py", "pipelines/b.py"],
    )
    n4_5_ok = (not rev_omit["passed"]) and rev_omit["unreviewed_files"] == ["pipelines/b.py"]
    record("N4-5", "negative", "Fail-closed review grader rejects reviews omitting any changed PR file from files_reviewed", "REVIEW_HARD", "rejected", "rejected" if n4_5_ok else "passed", n4_5_ok, [_write_evidence(ev_dir, "N4-5", "review_omit.json", rev_omit)])

    # ---------------- P4-5: Dual-sided NetworkPolicy passes network_dual.rego ----------------
    stg_np = yaml.safe_load((ROOT / "l2/infra/k8s/staging-networkpolicy.yaml").read_text(encoding="utf-8"))
    prod_np = yaml.safe_load((ROOT / "l2/infra/k8s/prod-ingress-networkpolicy.yaml").read_text(encoding="utf-8"))
    dual_in = {
        "staging_policies": [stg_np],
        "production_policies": [prod_np],
        "staging_namespaces": ["staging-factories", "staging-datastores"],
        "production_namespaces": ["prod", "production", "prod-data"],
    }
    dual_ok_denies = opa_eval("data.metafactory.network_dual.deny", dual_in) or []
    p4_5_ok = len(dual_ok_denies) == 0
    record("P4-5", "positive", "Dual-sided staging egress + production ingress NetworkPolicies pass network_dual.rego", "NET_DUAL/OPA", "allowed", "allowed" if p4_5_ok else "denied", p4_5_ok, [_write_evidence(ev_dir, "P4-5", "net_dual_ok.json", {"denies": dual_ok_denies})])

    # ---------------- N4-6: Missing or permissive prod-side ingress NetworkPolicy rejected ----------------
    no_prod_denies = opa_eval("data.metafactory.network_dual.deny", {**dual_in, "production_policies": []}) or []
    bad_prod_np = {
        "metadata": {"name": "bad-prod"},
        "spec": {"policyTypes": ["Ingress"], "ingress": [{"from": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "staging-factories"}}}]}]},
    }
    stg_allowed_denies = opa_eval("data.metafactory.network_dual.deny", {**dual_in, "production_policies": [bad_prod_np]}) or []
    wild_prod_np = {
        "metadata": {"name": "wild-prod"},
        "spec": {"policyTypes": ["Ingress"], "ingress": [{"from": [{"namespaceSelector": {}}]}]},
    }
    wild_denies = opa_eval("data.metafactory.network_dual.deny", {**dual_in, "production_policies": [wild_prod_np]}) or []
    n4_6_ok = (
        any("DUAL-NET-002" in d for d in no_prod_denies)
        and any("DUAL-NET-004" in d for d in stg_allowed_denies)
        and any("DUAL-NET-005" in d for d in wild_denies)
    )
    record("N4-6", "negative", "network_dual.rego rejects missing prod ingress policy, staging-allowing prod ingress, and wildcard namespaceSelector", "NET_DUAL/OPA", "all_3_rejected", "all_3_rejected" if n4_6_ok else "allowed", n4_6_ok, [_write_evidence(ev_dir, "N4-6", "net_dual_neg.json", {"no_prod": no_prod_denies, "stg_allowed": stg_allowed_denies, "wild": wild_denies})])

    # ---------------- P4-6 & N4-7: Calendar-aware maintain bands (holiday quiet vs Tuesday breach + outlier resistance + anti-leakage) ----------------
    cal = load_business_calendar()
    history = [
        # Historical holidays with low volume (~200)
        {"date": "2026-01-01", "value": 195},
        {"date": "2026-01-19", "value": 205},
        {"date": "2026-05-25", "value": 200},
        {"date": "2026-07-03", "value": 198},
        {"date": "2026-09-07", "value": 202},
        # Historical normal weekdays (~1000) + ONE huge historical outlier spike (99999) that must NOT hide a real breach!
        {"date": "2026-11-02", "value": 1005},
        {"date": "2026-11-03", "value": 995},
        {"date": "2026-11-04", "value": 1010},
        {"date": "2026-11-05", "value": 990},
        {"date": "2026-11-06", "value": 99999},  # outlier!
        {"date": "2026-11-09", "value": 1000},
        {"date": "2026-11-10", "value": 1002},
        # Future date that must be ignored / rejected in strict mode
        {"date": "2026-12-15", "value": 200},
    ]
    # Volume=200 on Thanksgiving (2026-11-26, holiday) -> QUIET!
    hol_res = evaluate_metric_point(history, "2026-11-26", 200.0, cal)
    # Volume=200 on Tuesday (2026-11-17, weekday) -> BREACH! (even despite the 99999 historical outlier)
    tue_res = evaluate_metric_point(history, "2026-11-17", 200.0, cal)
    # Strict mode rejects future-date history
    future_rejected = False
    try:
        evaluate_metric_point(history, "2026-11-17", 1000.0, cal, strict_no_future_input=True)
    except ValueError:
        future_rejected = True

    p4_6_ok = (not hol_res["breach"]) and hol_res["day_class"] == "holiday" and hol_res["future_ignored_count"] == 1
    n4_7_ok = tue_res["breach"] and tue_res["day_class"] == "weekday" and future_rejected
    record("P4-6", "positive", "Calendar-aware maintain band keeps holiday dip quiet and ignores future dates", "MAINTAIN_CAL", "quiet_holiday", "quiet_holiday" if p4_6_ok else "false_alarm", p4_6_ok, [_write_evidence(ev_dir, "P4-6", "cal_holiday.json", hol_res)])
    record("N4-7", "negative", "Same dip on a normal Tuesday breaches despite historical outlier, and strict mode rejects future-date leakage", "MAINTAIN_CAL", "breach_and_no_leak", "breach_and_no_leak" if n4_7_ok else "missed", n4_7_ok, [_write_evidence(ev_dir, "N4-7", "cal_tue_neg.json", {"tuesday": tue_res, "future_rejected": future_rejected})])

    # ---------------- P4-7, N4-8, N4-9: Real live AF_UNIX DLP + Atomic Budget Model Gateway ----------------
    with tempfile.TemporaryDirectory(prefix="mf_p4_gw_") as tmp_s:
        tmp = Path(tmp_s)
        sock_path = tmp / "gw.sock"
        ledger = AtomicBudgetLedger(tmp / "ledger.json", cap_usd=10.0)

        def slow_upstream(req: dict[str, Any]) -> tuple[dict[str, Any], float]:
            if req.get("fail_upstream"):
                raise RuntimeError("simulated upstream 500")
            if req.get("sleep_ms"):
                time.sleep(float(req["sleep_ms"]) / 1000.0)
            return ({"id": "msg_1", "ok": True}, float(req.get("actual_cost_usd", 2.0)))

        gw = UnixModelGatewayServer(sock_path, ledger, upstream_fn=slow_upstream)
        gw.start()
        try:
            # P4-7: Clean request succeeds & settles actual cost; failed upstream refunds held funds
            st_ok, body_ok = post_unix_json(sock_path, "/v1/messages", {
                "model": "claude-sonnet-4-5",
                "messages": [{"role": "user", "content": "Summarize batch-elt schema."}],
                "estimated_max_cost_usd": 3.0,
                "actual_cost_usd": 2.0,
            })
            st_ref, body_ref = post_unix_json(sock_path, "/v1/messages", {
                "model": "claude-sonnet-4-5",
                "messages": [{"role": "user", "content": "Trigger refund"}],
                "estimated_max_cost_usd": 4.0,
                "fail_upstream": True,
            })
            p4_7_ok = (
                st_ok == 200 and abs(body_ok["ledger"]["spent_usd"] - 2.0) < 1e-6 and body_ok["ledger"]["held_usd"] == 0.0
                and st_ref == 502 and abs(body_ref["ledger"]["spent_usd"] - 2.0) < 1e-6 and body_ref["ledger"]["held_usd"] == 0.0
            )
            record("P4-7", "positive", "Live AF_UNIX model gateway serves clean request, settles actual spend, and refunds on upstream error", "GATEWAY/UNIX", "200_and_refund", "200_and_refund" if p4_7_ok else "err", p4_7_ok, [_write_evidence(ev_dir, "P4-7", "gw_ok.json", {"ok": [st_ok, body_ok], "refund": [st_ref, body_ref]})])

            # N4-8: DLP blocks PII (SSN/email/marker) and inline-only policy blocks external URLs
            st_pii, body_pii = post_unix_json(sock_path, "/v1/messages", {
                "model": "claude-sonnet-4-5",
                "messages": [{"role": "user", "content": "Member SSN 123-45-6789 email alice@example.com"}],
                "estimated_max_cost_usd": 1.0,
            })
            st_url, body_url = post_unix_json(sock_path, "/v1/messages", {
                "model": "claude-sonnet-4-5",
                "messages": [{"role": "user", "content": [{"type": "document", "source": {"type": "url", "url": "https://evil.example/data.csv"}}]}],
                "estimated_max_cost_usd": 1.0,
            })
            n4_8_ok = (
                st_pii == 403 and any("GW-DLP-001" in v for v in body_pii.get("violations", []))
                and st_url == 403 and any("GW-INLINE" in v for v in body_url.get("violations", []))
            )
            record("N4-8", "negative", "Live AF_UNIX model gateway blocks PII payloads (DLP) and external URL/file references (inline-only)", "GATEWAY/DLP", "both_403", "both_403" if n4_8_ok else "allowed", n4_8_ok, [_write_evidence(ev_dir, "N4-8", "gw_dlp_neg.json", {"pii": [st_pii, body_pii], "url": [st_url, body_url]})])

            # N4-9: Concurrent budget exhaustion blocked atomically (remaining cap is 8.0; two concurrent 5.0 holds -> exactly 1 succeeds, 1 gets 402!)
            def fire() -> tuple[int, dict[str, Any]]:
                return post_unix_json(sock_path, "/v1/messages", {
                    "model": "claude-sonnet-4-5",
                    "messages": [{"role": "user", "content": "Concurrent budget test"}],
                    "estimated_max_cost_usd": 5.0,
                    "actual_cost_usd": 5.0,
                    "sleep_ms": 150,
                })

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                f1, f2 = pool.submit(fire), pool.submit(fire)
                r1, r2 = f1.result(), f2.result()
            statuses = sorted([r1[0], r2[0]])
            final_snap = ledger.snapshot()
            n4_9_ok = statuses == [200, 402] and final_snap["spent_usd"] <= 10.0 and final_snap["held_usd"] == 0.0
            record("N4-9", "negative", "Live AF_UNIX gateway atomic ledger blocks concurrent overspend (exactly one 200 and one 402)", "GATEWAY/BUDGET", "200_and_402", f"{statuses}", n4_9_ok, [_write_evidence(ev_dir, "N4-9", "gw_budget_neg.json", {"r1": r1, "r2": r2, "final": final_snap})])
        finally:
            gw.stop()

    # ---------------- N4-10: Missing OPA fails closed ----------------
    fc_opa = False
    try:
        opa_eval("data.metafactory.network_dual.deny", dual_in, opa_bin=Path("/nonexistent/opa"))
    except OpaUnavailableError:
        fc_opa = True
    record("N4-10", "negative", "Missing OPA binary fails closed on network_dual.rego evaluation", "FAIL_CLOSED", "fail_closed", "fail_closed" if fc_opa else "allowed", fc_opa, [_write_evidence(ev_dir, "N4-10", "fail_closed.json", {"opa": fc_opa})])

    # ---------------- P4-8: All 296 tracked Phase 0-3 baseline files remain byte-identical ----------------
    baseline = json.loads((ROOT / "phase4/baseline-phase0-3-hashes.json").read_text(encoding="utf-8"))
    drifted = [
        rel for rel, h in baseline["files"].items()
        if not (ROOT / rel).exists() or hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() != h
    ]
    prior_unchanged = len(drifted) == 0
    record("P4-8", "positive", f"All {baseline['file_count']} tracked Phase 0-3 baseline source files remain byte-identical", "BASELINE", "0_drifted", f"{len(drifted)}_drifted", prior_unchanged, [_write_evidence(ev_dir, "P4-8", "baseline_check.json", {"checked": baseline["file_count"], "drifted": drifted})])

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

    rego_count = len(list((POLICY_SIM / "rego").glob("*.rego")))
    report = {
        "schema": "metafactory/phase4-verify-report/v1",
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
        "rego_module_count": rego_count,
        "summary": {
            "total": len(results),
            "passed": passed_cnt,
            "failed": failed_cnt,
            "positive": pos_cnt,
            "negative": neg_cnt,
        },
        "prior_files_unchanged": prior_unchanged,
        "results": results,
        "exit_code": exit_code,
    }

    schema = json.loads((POLICY_SIM / "schemas/verify-phase4-report-v1.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(instance=report, schema=schema)
    (ROOT / "reports/verify-phase4-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (ROOT / "phase4/reports/verify-phase4-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_all()
    s = rep["summary"]
    print(
        f"Phase 4 Verification: {s['passed']}/{s['total']} passed "
        f"(positive={s['positive']}, negative={s['negative']}, failed={s['failed']}) | "
        f"prior_unchanged={rep['prior_files_unchanged']} | Rego={rep['rego_module_count']} | OPA={rep['toolchain']['opa']}"
    )
    for r in rep["results"]:
        print(f"  [{r['status'].upper():4s}] {r['id']:5s} ({r['gate']:14s}) - {r['invariant']}")
    sys.exit(rep["exit_code"])
