"""Deterministic affected-profile detector (v1.0 Section 5.4 & 8.2 #3)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILES_PATH = ROOT / "reference-factories" / "profiles.yaml"
MAP_PATH = ROOT / "reference-factories" / "affected-profile-map.yaml"


def get_enabled_profiles(profiles_path: Path = PROFILES_PATH) -> list[str]:
    cfg = yaml.safe_load(profiles_path.read_text(encoding="utf-8"))
    return [name for name, meta in cfg["profiles"].items() if meta.get("enabled")]


def detect_affected_profiles(
    changed_paths: list[str],
    profiles_path: Path = PROFILES_PATH,
    map_path: Path = MAP_PATH,
) -> dict[str, Any]:
    enabled = get_enabled_profiles(profiles_path)
    mp = yaml.safe_load(map_path.read_text(encoding="utf-8"))
    three_triggers: list[str] = mp["three_run_triggers"]
    shared_prefixes: list[str] = mp["shared_core_prefixes"]
    prof_markers: dict[str, list[str]] = mp["profile_specific_markers"]

    affected: set[str] = set()
    runs_per_profile = 1
    reasons: list[str] = []

    if not changed_paths:
        return {"profiles": enabled, "runs_per_profile": 1, "reasons": ["empty diff -> fail-safe all"]}

    for raw in changed_paths:
        p = raw.removeprefix("./").lstrip("/")
        if any(t in p for t in three_triggers):
            affected.update(enabled)
            runs_per_profile = 3
            reasons.append(f"{p} -> 3-run trigger (model/prompt/agent/harness)")
            continue
        if any(p.startswith(sp) for sp in shared_prefixes):
            affected.update(enabled)
            reasons.append(f"{p} -> shared core (all enabled profiles)")
            continue
        matched_prof = False
        for prof, markers in prof_markers.items():
            if prof in enabled and any(m in p for m in markers):
                affected.add(prof)
                matched_prof = True
                reasons.append(f"{p} -> profile-specific ({prof})")
        if not matched_prof:
            affected.update(enabled)
            reasons.append(f"{p} -> unmapped path (fail-safe all enabled profiles)")

    return {
        "profiles": [p for p in enabled if p in affected],
        "runs_per_profile": runs_per_profile,
        "reasons": reasons,
    }
