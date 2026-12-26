"""Hardened L1->L2 Upward Feedback Intake (Contract C): deterministic signatures only, weekly cap, mandatory human triage."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "policy-sim") not in sys.path:
    sys.path.insert(0, str(ROOT / "policy-sim"))

from lib.opa_client import opa_eval

DEFAULT_LIMITS_CONFIG = ROOT / "policy-sim" / "config" / "feedback-limits.yaml"


def _sig_key(sig: dict[str, str]) -> str:
    canonical = "|".join(
        sig[k] for k in ("blueprint_version", "profile", "gate_id", "failing_check_id", "error_class", "component")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _iso_week(iso_date_str: str) -> str:
    d = date.fromisoformat(iso_date_str[:10])
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


class FeedbackIntake:
    def __init__(
        self,
        out_dir: Path,
        limits_config_path: Path = DEFAULT_LIMITS_CONFIG,
        opa_bin: str | Path | None = None,
    ) -> None:
        if not limits_config_path.exists():
            raise FileNotFoundError(f"FAIL-CLOSED: feedback limits config missing: {limits_config_path}")
        cfg = yaml.safe_load(limits_config_path.read_text(encoding="utf-8"))
        self.threshold = int(cfg["distinct_factory_threshold"])
        self.weekly_limit = int(cfg["max_auto_intents_per_iso_week"])
        self.mandatory_triage = bool(cfg["mandatory_human_triage"])
        self.out_dir = out_dir
        self.opa_bin = opa_bin
        self.seen_factories: dict[str, set[str]] = {}
        self.opened_by_week: dict[str, list[str]] = {}
        self.queued: list[dict[str, Any]] = []
        self.opened_keys: set[str] = set()

    def ingest(self, payload: dict[str, Any]) -> dict[str, Any]:
        # 1. OPA payload hygiene check (blocks raw prose & incomplete signatures)
        denies = opa_eval("data.metafactory.feedback.deny_payload", {"payload": payload}, opa_bin=self.opa_bin) or []
        if denies:
            return {"accepted": False, "action": "rejected", "violations": sorted(denies)}

        sig = payload["signature"]
        skey = _sig_key(sig)
        fid = payload["factory_id"]
        week = _iso_week(payload.get("observed_at", "2026-12-25"))

        self.seen_factories.setdefault(skey, set()).add(fid)
        distinct_cnt = len(self.seen_factories[skey])

        if skey in self.opened_keys:
            return {"accepted": True, "action": "already_opened", "signature_key": skey, "distinct_factories": distinct_cnt}

        opened_cnt = len(self.opened_by_week.get(week, []))
        open_inp = {
            "distinct_factories": distinct_cnt,
            "threshold": self.threshold,
            "opened_this_week": opened_cnt,
            "weekly_limit": self.weekly_limit,
            "triage_required": self.mandatory_triage,
        }
        open_denies = opa_eval("data.metafactory.feedback.deny_open", open_inp, opa_bin=self.opa_bin) or []

        if not open_denies:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            intent_path = self.out_dir / f"l2-intent-{week}-{skey}.md"
            intent_md = f"""---
triage_required: true
source: upward-feedback-contract-c
iso_week: "{week}"
signature_key: "{skey}"
distinct_factories: {sorted(self.seen_factories[skey])}
---
# L2 Intent (Auto-Opened, Human Triage Required): {sig['error_class']} in {sig['component']}

## Deterministic Failure Signature
```json
{json.dumps(sig, indent=2)}
```

## Observed Across Factories
{", ".join(sorted(self.seen_factories[skey]))}

## Required Action
Platform owner must triage before this enters L2 Design.
"""
            intent_path.write_text(intent_md, encoding="utf-8")
            self.opened_by_week.setdefault(week, []).append(skey)
            self.opened_keys.add(skey)
            return {
                "accepted": True,
                "action": "intent_opened",
                "signature_key": skey,
                "distinct_factories": distinct_cnt,
                "triage_required": True,
                "intent_path": str(intent_path),
            }

        if any("FB-OPEN-002" in d for d in open_denies) and not any("FB-OPEN-001" in d for d in open_denies):
            self.queued.append({"week": week, "signature_key": skey, "signature": sig})
            return {
                "accepted": True,
                "action": "queued_weekly_cap",
                "signature_key": skey,
                "distinct_factories": distinct_cnt,
                "violations": sorted(open_denies),
            }

        return {
            "accepted": True,
            "action": "below_threshold",
            "signature_key": skey,
            "distinct_factories": distinct_cnt,
            "violations": sorted(open_denies),
        }
