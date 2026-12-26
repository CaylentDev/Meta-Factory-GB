"""Full-tier nightly/pre-release reference-factory regression evals: pass@3 + policy-owned budget cap."""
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

from evals.affected_profiles import get_enabled_profiles
from generator.stamp import CopierUnavailableError, compute_blueprint_digest, stamp_factory
from lib.opa_client import OpaUnavailableError

DEFAULT_BUDGET_CONFIG = ROOT / "policy-sim" / "config" / "eval-budget.yaml"


def run_full_tier(
    blueprint_repo: Path,
    candidate_ref: str,
    previous_pass_at_3: dict[str, int],
    scripted_outcomes: dict[str, list[bool]] | None = None,
    projected_model_spend_usd: float = 12.0,
    projected_ci_minutes: float = 28.0,
    policy_owner_budget_override: bool = False,
    budget_config_path: Path = DEFAULT_BUDGET_CONFIG,
    copier_bin: str | Path | None = None,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    if not budget_config_path.exists():
        raise FileNotFoundError(f"FAIL-CLOSED: policy budget config missing: {budget_config_path}")

    bcfg = yaml.safe_load(budget_config_path.read_text(encoding="utf-8"))["full_tier_budget"]
    max_usd = float(bcfg["max_model_spend_usd"])
    max_min = float(bcfg["max_ci_minutes"])
    candidate_digest = compute_blueprint_digest(blueprint_repo)

    if (projected_model_spend_usd > max_usd or projected_ci_minutes > max_min) and not policy_owner_budget_override:
        return {
            "tier": "full",
            "status": "blocked_budget",
            "passed": False,
            "candidate_ref": candidate_ref,
            "candidate_digest": candidate_digest,
            "profiles_skipped": 0,
            "projected_model_spend_usd": projected_model_spend_usd,
            "projected_ci_minutes": projected_ci_minutes,
            "budget_cap": {"max_model_spend_usd": max_usd, "max_ci_minutes": max_min},
            "policy_owner_budget_override": False,
            "violations": [
                f"FULL-BUDGET-001: projected spend (USD {projected_model_spend_usd:.2f}, {projected_ci_minutes}m) exceeds policy cap (USD {max_usd:.2f}, {max_min}m); awaiting policy-owner decision"
            ],
            "profile_scores": {},
        }

    profiles_cfg = yaml.safe_load((ROOT / "reference-factories" / "profiles.yaml").read_text(encoding="utf-8"))
    enabled = get_enabled_profiles()
    violations: list[str] = []
    profile_scores: dict[str, Any] = {}

    with tempfile.TemporaryDirectory(prefix="mf_full_") as tmp_s:
        tmp = Path(tmp_s)
        for prof in enabled:
            m_path = ROOT / profiles_cfg["profiles"][prof]["benchmark_manifest"]
            det_dir = tmp / f"full-{prof}"
            try:
                rec = stamp_factory(
                    m_path, det_dir,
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
            pass_count = sum(1 for x in runs if x)
            prev_count = int(previous_pass_at_3.get(prof, 3))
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
        "tier": "full",
        "status": "passed" if len(violations) == 0 else "failed",
        "passed": len(violations) == 0,
        "candidate_ref": candidate_ref,
        "candidate_digest": candidate_digest,
        "profiles_skipped": 0,
        "projected_model_spend_usd": projected_model_spend_usd,
        "projected_ci_minutes": projected_ci_minutes,
        "budget_cap": {"max_model_spend_usd": max_usd, "max_ci_minutes": max_min},
        "policy_owner_budget_override": policy_owner_budget_override,
        "violations": violations,
        "profile_scores": profile_scores,
    }
