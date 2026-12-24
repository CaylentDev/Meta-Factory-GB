"""Protected-path, infra/, and REVIEW.local.md guard backed by real OPA."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from lib.opa_client import opa_eval

ROOT = Path(__file__).resolve().parents[2]
RUBRIC_PATH = ROOT / "policy-sim" / "review" / "rubric.yaml"


def load_base_min_severities() -> dict[str, str]:
    rubric = yaml.safe_load(RUBRIC_PATH.read_text(encoding="utf-8"))
    return {rid: r["min_severity"] for rid, r in rubric["rules"].items()}


def parse_review_local_overrides(review_local_path: Path | None) -> dict[str, str]:
    """Parse structured override lines like 'RULE_ID: severity' from REVIEW.local.md."""
    if not review_local_path or not review_local_path.exists():
        return {}
    overrides: dict[str, str] = {}
    text = review_local_path.read_text(encoding="utf-8")
    for line in text.splitlines():
        m = re.match(r"^\s*-?\s*([A-Z]+-\d+)\s*:\s*(info|minor|important|blocker)\s*$", line.strip(), re.I)
        if m:
            overrides[m.group(1).upper()] = m.group(2).lower()
    return overrides


def evaluate_paths(
    actor: str,
    changed_paths: list[str],
    lock_active: bool = True,
    l2_infra_human_approved: bool = False,
    review_local_path: Path | None = None,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    inp = {
        "actor": actor,
        "changed_paths": [p.removeprefix("./").lstrip("/") for p in changed_paths],
        "lock_active": lock_active,
        "l2_infra_human_approved": l2_infra_human_approved,
        "review_base_min_severity": load_base_min_severities(),
        "review_local_overrides": parse_review_local_overrides(review_local_path),
    }
    denies = opa_eval("data.metafactory.paths.deny", inp, opa_bin=opa_bin) or []
    return {
        "passed": len(denies) == 0,
        "violations": sorted(denies),
        "actor": actor,
        "changed_paths": inp["changed_paths"],
    }
