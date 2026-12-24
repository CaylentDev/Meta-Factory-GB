"""Maintain loop: seasonality- and business-day-aware bands.yaml detector + Contract C failure signature."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import yaml


def evaluate_bands(
    bands_path: Path,
    observations: list[dict[str, Any]],
    incident_out_dir: Path | None = None,
) -> dict[str, Any]:
    """
    observations: list of {"date": "YYYY-MM-DD", "row_count": int} ordered chronologically.
    Weekend/holiday dips are evaluated against their own seasonal baselines (or skipped for business-day breach),
    so holidays/weekends do not spam intents. Persistent drops across business days trigger diagnosis + intent.md.
    """
    cfg = yaml.safe_load(bands_path.read_text(encoding="utf-8"))
    metric_cfg = cfg["metrics"]["claims_enriched_row_count"]
    holidays = set(cfg.get("holidays", []))
    dow_baselines: dict[str, float] = metric_cfg["day_of_week_baselines"]
    tol = float(metric_cfg["tolerance_pct"]) / 100.0
    min_consec_bdays = int(metric_cfg["diagnosis_tier"]["consecutive_business_days"])

    consecutive_bday_breaches = 0
    evaluated: list[dict[str, Any]] = []
    breached_dates: list[str] = []

    for obs in observations:
        d = date.fromisoformat(obs["date"])
        dow = d.strftime("%a").lower()
        is_holiday = obs["date"] in holidays
        is_weekend = dow in {"sat", "sun"}
        baseline = float(dow_baselines.get("holiday" if is_holiday else dow, dow_baselines["mon"]))
        lower = baseline * (1.0 - tol)
        upper = baseline * (1.0 + tol)
        val = float(obs["row_count"])
        out_of_band = val < lower or val > upper

        if is_weekend or is_holiday:
            # Seasonal day: does not increment business-day breach counter
            status = "seasonal_ignored"
        elif out_of_band:
            consecutive_bday_breaches += 1
            breached_dates.append(obs["date"])
            status = "business_day_breach"
        else:
            consecutive_bday_breaches = 0
            status = "ok"

        evaluated.append({
            "date": obs["date"],
            "dow": dow,
            "holiday": is_holiday,
            "row_count": obs["row_count"],
            "baseline": baseline,
            "lower": lower,
            "upper": upper,
            "status": status,
        })

    triggered = consecutive_bday_breaches >= min_consec_bdays
    signature = None
    incident_path = None

    if triggered:
        # Contract C deterministic failure signature (Section 2.3)
        signature = {
            "blueprint_version": cfg["factory"]["blueprint_version"],
            "profile": cfg["factory"]["profile"],
            "gate_id": "MAINTAIN",
            "failing_check_id": "claims_enriched_row_count",
            "error_class": "volume_band_breach",
            "component": "pipelines/models/claims_enriched.sql",
        }
        if incident_out_dir is not None:
            incident_out_dir.mkdir(parents=True, exist_ok=True)
            incident_path = incident_out_dir / f"incident-{breached_dates[-1]}-intent.md"
            incident_md = f"""# Intent: Investigate persistent row-count drop on claims_enriched

## Problem
`claims_enriched` row counts breached the seasonality-adjusted lower band across {consecutive_bday_breaches} consecutive business days ({", ".join(breached_dates[-min_consec_bdays:])}).

## Proposed outcome
Trace upstream schema or extract changes via OpenLineage, restore expected row volumes, and add a regression eval through `factory-test-author[bot]`.

## Affected users and systems
- Analytics consumers of `claims_enriched`
- `factory-claims-analytics`

## Constraints
- Follow full G0 -> G5 loop; no manual edits to locked evals.

## Deterministic failure signature (Contract C)
```json
{json.dumps(signature, indent=2)}
```
"""
            incident_path.write_text(incident_md, encoding="utf-8")

    return {
        "triggered": triggered,
        "consecutive_business_day_breaches": consecutive_bday_breaches,
        "evaluated": evaluated,
        "failure_signature": signature,
        "incident_intent_path": str(incident_path) if incident_path else None,
    }
