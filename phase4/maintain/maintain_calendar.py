"""Calendar-aware, outlier-resistant (median/MAD) maintain bands with strict anti-future-leakage."""
from __future__ import annotations

import calendar as pycal
import statistics
from datetime import date
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CALENDAR_PATH = Path(__file__).resolve().parent / "business_calendar.yaml"


def load_business_calendar(path: Path = DEFAULT_CALENDAR_PATH) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"FAIL-CLOSED: business calendar missing: {path}")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def classify_day(date_str: str, cal: dict[str, Any]) -> str:
    """Classify a YYYY-MM-DD date as 'holiday', 'weekend', 'month_end', or 'weekday'."""
    d = date.fromisoformat(date_str)
    holidays = set(cal.get("holidays") or [])
    if date_str in holidays:
        return "holiday"
    if d.weekday() in set(cal.get("weekend_days") or [5, 6]):
        return "weekend"
    days_in_month = pycal.monthrange(d.year, d.month)[1]
    window = int(cal.get("month_end_window_days", 2))
    if d.day > days_in_month - window:
        return "month_end"
    return "weekday"


def evaluate_metric_point(
    history: list[dict[str, Any]],
    target_date: str,
    target_value: float,
    cal: dict[str, Any],
    z_threshold: float = 3.5,
    hard_min: float | None = None,
    hard_max: float | None = None,
    strict_no_future_input: bool = False,
) -> dict[str, Any]:
    """Evaluate target_value on target_date using robust median/MAD strictly over prior same-class dates."""
    target_d = date.fromisoformat(target_date)
    day_class = classify_day(target_date, cal)

    future_dates = [r["date"] for r in history if date.fromisoformat(r["date"]) >= target_d]
    if strict_no_future_input and future_dates:
        raise ValueError(f"MAINTAIN-LEAK-001: future/same-day history supplied for {target_date}: {future_dates}")

    # Hard safety limits always apply
    if hard_min is not None and target_value < hard_min:
        return {
            "breach": True, "day_class": day_class, "reason": f"below hard_min ({target_value} < {hard_min})",
            "history_used_count": 0, "future_ignored_count": len(future_dates),
        }
    if hard_max is not None and target_value > hard_max:
        return {
            "breach": True, "day_class": day_class, "reason": f"above hard_max ({target_value} > {hard_max})",
            "history_used_count": 0, "future_ignored_count": len(future_dates),
        }

    # Filter STRICTLY to prior dates (< target_date) of the same day_class
    prior_same_class = [
        float(r["value"])
        for r in history
        if date.fromisoformat(r["date"]) < target_d and classify_day(r["date"], cal) == day_class
    ]

    if len(prior_same_class) < 3:
        return {
            "breach": False,
            "day_class": day_class,
            "reason": "insufficient_class_history_hard_limits_ok",
            "history_used_count": len(prior_same_class),
            "future_ignored_count": len(future_dates),
        }

    med = statistics.median(prior_same_class)
    abs_devs = [abs(x - med) for x in prior_same_class]
    mad = statistics.median(abs_devs)
    # Consistent scale factor for normal distribution; floor prevents zero-MAD divide-by-zero
    scaled_mad = max(1.4826 * mad, max(abs(med) * 0.02, 1e-6))
    mod_z = abs(target_value - med) / scaled_mad
    breach = mod_z > z_threshold

    return {
        "breach": breach,
        "day_class": day_class,
        "median": round(med, 4),
        "mad": round(mad, 4),
        "modified_z": round(mod_z, 4),
        "z_threshold": z_threshold,
        "history_used_count": len(prior_same_class),
        "future_ignored_count": len(future_dates),
        "reason": "robust_band_breach" if breach else "within_calendar_band",
    }
