"""Release-candidate eligibility gate backed by real OPA (policy-sim/rego/release.rego)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "policy-sim") not in sys.path:
    sys.path.insert(0, str(ROOT / "policy-sim"))

from lib.opa_client import opa_eval


def evaluate_release_candidate(
    candidate_digest: str,
    fast_tier_report: dict[str, Any],
    full_tier_report: dict[str, Any],
    platform_human_approved: bool = True,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    inp = {
        "candidate_digest": candidate_digest,
        "fast_tier": {
            "passed": bool(fast_tier_report.get("passed")),
            "candidate_digest": fast_tier_report.get("candidate_digest", ""),
        },
        "full_tier": {
            "passed": bool(full_tier_report.get("passed")),
            "candidate_digest": full_tier_report.get("candidate_digest", ""),
            "profiles_skipped": int(full_tier_report.get("profiles_skipped", 0)),
            "projected_model_spend_usd": float(full_tier_report.get("projected_model_spend_usd", 0.0)),
            "projected_ci_minutes": float(full_tier_report.get("projected_ci_minutes", 0.0)),
            "budget_cap": full_tier_report.get("budget_cap", {"max_model_spend_usd": 50.0, "max_ci_minutes": 90.0}),
            "policy_owner_budget_override": bool(full_tier_report.get("policy_owner_budget_override", False)),
        },
        "platform_human_approved": platform_human_approved,
    }
    denies = opa_eval("data.metafactory.release.deny", inp, opa_bin=opa_bin) or []
    return {
        "eligible": len(denies) == 0,
        "violations": sorted(denies),
        "candidate_digest": candidate_digest,
        "signing": "unsigned-local",
    }
