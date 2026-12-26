"""Hardened repository path normalizer and protected-path guard."""
from __future__ import annotations

import unicodedata
from typing import Iterable


def normalize_path(path: str) -> str:
    """Apply Unicode NFKC normalization and full case-folding."""
    return unicodedata.normalize("NFKC", path).casefold()


def validate_repo_path(path: str) -> list[str]:
    """Return violations if a repository-relative path is malformed or adversarial."""
    violations: list[str] = []
    if not path:
        return ["PATH-HARD-001: empty path"]
    if "\x00" in path:
        violations.append("PATH-HARD-002: null byte in path")
    if any(unicodedata.category(ch).startswith("C") for ch in path):
        violations.append("PATH-HARD-003: control or invisible Unicode character in path")
    if path.startswith("/") or "\\" in path:
        violations.append("PATH-HARD-004: path must be relative POSIX (no leading '/' or backslash)")

    norm = normalize_path(path)
    segments = norm.split("/")
    for seg in segments:
        if seg in ("", ".", ".."):
            violations.append(f"PATH-HARD-005: forbidden path segment {seg!r}")
        if seg == ".git":
            violations.append("PATH-HARD-006: touching '.git' is unconditionally forbidden")
    return sorted(set(violations))


def _matches_pattern(norm_path: str, pattern: str) -> bool:
    norm_pat = normalize_path(pattern)
    if norm_pat.endswith("/**"):
        prefix = norm_pat[:-3]
        return norm_path == prefix or norm_path.startswith(prefix + "/")
    if norm_pat.endswith("/"):
        return norm_path.startswith(norm_pat) or norm_path == norm_pat[:-1]
    return norm_path == norm_pat


def is_protected_path(path: str, protected_patterns: Iterable[str]) -> bool:
    norm = normalize_path(path)
    return any(_matches_pattern(norm, pat) for pat in protected_patterns)


def check_write_paths(
    changed_paths: Iterable[str],
    allowed_patterns: Iterable[str],
    protected_patterns: Iterable[str],
) -> dict[str, object]:
    """Validate every changed path against syntax, protected list, and allowed scope."""
    violations: list[str] = []
    allowed_list = list(allowed_patterns)
    protected_list = list(protected_patterns)

    for raw in changed_paths:
        errs = validate_repo_path(raw)
        if errs:
            violations.extend(f"{raw!r}: {e}" for e in errs)
            continue
        norm = normalize_path(raw)
        if any(_matches_pattern(norm, pat) for pat in protected_list):
            violations.append(f"PATH-HARD-007: {raw!r} matches a protected path")
            continue
        if not any(_matches_pattern(norm, pat) for pat in allowed_list):
            violations.append(f"PATH-HARD-008: {raw!r} is outside allowed_paths")

    return {"allowed": len(violations) == 0, "violations": violations}
