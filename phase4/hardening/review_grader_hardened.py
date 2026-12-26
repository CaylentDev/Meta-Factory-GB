"""Fail-closed review grader: unknown finding types -> blocker; every changed file must be reviewed."""
from __future__ import annotations

from typing import Any

SEVERITY_RANK = {"info": 0, "minor": 1, "major": 2, "blocker": 3}


def grade_review(
    review_doc: dict[str, Any],
    rubric_minimums: dict[str, str],
    changed_files: list[str],
) -> dict[str, Any]:
    """Grade a structured code/plan review fail-closed."""
    violations: list[str] = []
    graded_findings: list[dict[str, Any]] = []

    reviewed = review_doc.get("files_reviewed")
    if not isinstance(reviewed, list):
        violations.append("REV-HARD-001: review missing 'files_reviewed' list")
        reviewed_set: set[str] = set()
    else:
        reviewed_set = set(reviewed)

    unreviewed = sorted(set(changed_files) - reviewed_set)
    for f in unreviewed:
        violations.append(f"REV-HARD-002: changed file '{f}' omitted from files_reviewed")

    findings = review_doc.get("findings")
    if not isinstance(findings, list):
        violations.append("REV-HARD-003: review missing 'findings' list")
        findings = []

    for idx, f in enumerate(findings):
        if not isinstance(f, dict) or "type" not in f or "severity" not in f:
            violations.append(f"REV-HARD-004: malformed finding at index {idx}")
            continue
        ftype = str(f["type"])
        reported = str(f["severity"])
        if reported not in SEVERITY_RANK:
            violations.append(f"REV-HARD-005: unknown reported severity '{reported}' for finding '{ftype}'")
            effective = "blocker"
        elif ftype not in rubric_minimums:
            # Fail-closed: unknown finding types are promoted to blocker!
            effective = "blocker"
        else:
            min_sev = rubric_minimums[ftype]
            effective = reported if SEVERITY_RANK[reported] >= SEVERITY_RANK[min_sev] else min_sev

        graded = {**f, "reported_severity": reported, "effective_severity": effective, "known_type": ftype in rubric_minimums}
        graded_findings.append(graded)
        if effective == "blocker":
            reason = f"unknown finding type '{ftype}'" if ftype not in rubric_minimums else f"rubric minimum for '{ftype}'"
            violations.append(f"REV-HARD-006: blocking finding ({reason}) at {f.get('file', '?')}:{f.get('line', '?')}")

    return {
        "passed": len(violations) == 0,
        "unreviewed_files": unreviewed,
        "graded_findings": graded_findings,
        "violations": violations,
    }
