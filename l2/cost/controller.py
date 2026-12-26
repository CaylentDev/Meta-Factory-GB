"""OPA-enforced per-factory and fleet-wide cost controls (FR-7)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "policy-sim") not in sys.path:
    sys.path.insert(0, str(ROOT / "policy-sim"))

from lib.opa_client import opa_eval

DEFAULT_COST_BUDGETS = ROOT / "policy-sim" / "config" / "cost-budgets.yaml"


def evaluate_cost_control(
    factory_name: str,
    profile: str,
    change_cost_usd: float,
    factory_monthly_spend_usd: float,
    fleet_monthly_spend_usd: float,
    requested_gate_relaxations: list[str] | None = None,
    budget_config_path: Path = DEFAULT_COST_BUDGETS,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    if not budget_config_path.exists():
        raise FileNotFoundError(f"FAIL-CLOSED: cost budget config missing: {budget_config_path}")

    cfg = yaml.safe_load(budget_config_path.read_text(encoding="utf-8"))
    b = cfg["budgets"]
    prof_ov = (b.get("per_profile_overrides") or {}).get(profile, {})

    payload = {
        "factory_name": factory_name,
        "profile": profile,
        "change_cost_usd": float(change_cost_usd),
        "factory_budget_usd_per_change": float(prof_ov.get("budget_usd_per_change", b["default_factory_budget_usd_per_change"])),
        "factory_monthly_spend_usd": float(factory_monthly_spend_usd),
        "factory_monthly_cap_usd": float(prof_ov.get("monthly_cap_usd", b["factory_monthly_cap_usd"])),
        "fleet_monthly_spend_usd": float(fleet_monthly_spend_usd),
        "fleet_monthly_cap_usd": float(b["fleet_monthly_cap_usd"]),
        "flag_warning_ratio": float(b["flag_warning_ratio"]),
        "runaway_change_multiplier": float(b["runaway_change_multiplier"]),
        "requested_gate_relaxations": list(requested_gate_relaxations or []),
    }

    res = opa_eval("data.metafactory.cost", payload, opa_bin=opa_bin) or {}
    return {
        "factory_name": factory_name,
        "profile": profile,
        "decision": res.get("decision", "block"),
        "allow": bool(res.get("allow", False)),
        "gates_weakened": bool(res.get("gates_weakened", False)),
        "block_reasons": sorted(res.get("block_reasons") or []),
        "flag_reasons": sorted(res.get("flag_reasons") or []),
        "evaluated_input": payload,
    }
