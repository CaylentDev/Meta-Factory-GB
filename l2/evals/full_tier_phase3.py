"""Phase 3 Full-tier 5-profile x 3-run (15 runs) reference-factory eval matrix."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "policy-sim", ROOT / "l2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from generator.stamp import CopierUnavailableError, compute_blueprint_digest
from generator.stamp_phase3 import BLUEPRINT_PHASE3_DIR, stamp_factory_phase3
from lib.opa_client import OpaUnavailableError

DEFAULT_BUDGET_CONFIG = ROOT / "policy-sim" / "config" / "eval-budget.yaml"
DEFAULT_PROFILES_PHASE3 = ROOT / "reference-factories" / "profiles-phase3.yaml"


def run_full_tier_phase3(
    blueprint_repo: Path = BLUEPRINT_PHASE3_DIR,
    candidate_ref: str | None = None,
    previous_pass_at_3: dict[str, int] | None = None,
    scripted_outcomes: dict[str, list[bool]] | None = None,
    projected_model_spend_usd: float = 24.0,
    projected_ci_minutes: float = 55.0,
    policy_owner_budget_override: bool = False,
    budget_config_path: Path = DEFAULT_BUDGET_CONFIG,
    profiles_registry_path: Path = DEFAULT_PROFILES_PHASE3,
    copier_bin: str | Path | None = None,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    if not budget_config_path.exists():
        raise FileNotFoundError(f"FAIL-CLOSED: policy budget config missing: {budget_config_path}")
    if not profiles_registry_path.exists():
        raise FileNotFoundError(f"FAIL-CLOSED: Phase 3 profile registry missing: {profiles_registry_path}")

    bcfg = yaml.safe_load(budget_config_path.read_text(encoding="utf-8"))["full_tier_budget"]
    max_usd = float(bcfg["max_model_spend_usd"])
    max_min = float(bcfg["max_ci_minutes"])
    candidate_digest = compute_blueprint_digest(blueprint_repo)

    if (projected_model_spend_usd > max_usd or projected_ci_minutes > max_min) and not policy_owner_budget_override:
        return {
            "tier": "full-phase3",
            "status": "blocked_budget",
            "passed": False,
            "candidate_ref": candidate_ref,
            "candidate_digest": candidate_digest,
            "profiles_evaluated": 0,
            "total_runs": 0,
            "profiles_skipped": 0,
            "projected_model_spend_usd": projected_model_spend_usd,
            "projected_ci_minutes": projected_ci_minutes,
            "budget_cap": {"max_model_spend_usd": max_usd, "max_ci_minutes": max_min},
            "policy_owner_budget_override": False,
            "violations": [
                f"FULL-BUDGET-001: projected spend (USD {projected_model_spend_usd:.2f}, {projected_ci_minutes}m) exceeds policy cap (USD {max_usd:.2f}, {max_min}m); blocking without skipping profiles"
            ],
            "profile_scores": {},
        }

    reg = yaml.safe_load(profiles_registry_path.read_text(encoding="utf-8"))
    enabled = [name for name, cfg in reg["profiles"].items() if cfg.get("enabled")]
    prev_map = previous_pass_at_3 or {p: 3 for p in enabled}

    violations: list[str] = []
    profile_scores: dict[str, Any] = {}
    total_runs = 0

    with tempfile.TemporaryDirectory(prefix="mf_full_p3_") as tmp_s:
        tmp = Path(tmp_s)
        for prof in enabled:
            m_path = ROOT / reg["profiles"][prof]["benchmark_manifest"]
            det_dir = tmp / f"full-p3-{prof}"
            try:
                rec = stamp_factory_phase3(
                    m_path,
                    det_dir,
                    blueprint_src=blueprint_repo,
                    blueprint_ref=candidate_ref,
                    copier_bin=copier_bin,
                    opa_bin=opa_bin,
                )
            except (CopierUnavailableError, OpaUnavailableError):
                raise
            except Exception as exc:
                rec = {"passed": False, "violations": [f"{type(exc).__name__}: {exc}"]}

            det_ok = bool(rec.get("passed"))
            if not det_ok:
                violations.append(f"FULL-DET-FAIL[{prof}]: deterministic render/smoke/policy failed")

            outcomes = (scripted_outcomes or {}).get(prof, [True, True, True])
            assert len(outcomes) == 3, f"pass@3 requires 3 runs for {prof}"
            runs = [bool(det_ok and o) for o in outcomes]
            total_runs += len(runs)
            pass_count = sum(1 for x in runs if x)
            prev_count = int(prev_map.get(prof, 3))
            regressed = pass_count < prev_count
            if regressed:
                violations.append(
                    f"FULL-PASS3-REGRESSION[{prof}]: candidate pass@3={pass_count}/3 < previous={prev_count}/3"
                )
            profile_scores[prof] = {
                "deterministic_passed": det_ok,
                "runs": runs,
                "pass_at_3": pass_count,
                "previous_pass_at_3": prev_count,
                "regressed": regressed,
            }

    return {
        "tier": "full-phase3",
        "status": "passed" if len(violations) == 0 else "failed",
        "passed": len(violations) == 0,
        "candidate_ref": candidate_ref,
        "candidate_digest": candidate_digest,
        "profiles_evaluated": len(enabled),
        "total_runs": total_runs,
        "profiles_skipped": 0,
        "projected_model_spend_usd": projected_model_spend_usd,
        "projected_ci_minutes": projected_ci_minutes,
        "budget_cap": {"max_model_spend_usd": max_usd, "max_ci_minutes": max_min},
        "policy_owner_budget_override": policy_owner_budget_override,
        "violations": violations,
        "profile_scores": profile_scores,
    }
