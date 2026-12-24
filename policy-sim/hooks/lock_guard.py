"""Two-pass TDD lock for contracts/ and evals/ (Section 3.3, 4.4, 5.2)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

LOCKED_DIRS = ("contracts", "evals")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_locked_hashes(factory_root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for d in LOCKED_DIRS:
        base = factory_root / d
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc"):
                rel = p.relative_to(factory_root).as_posix()
                hashes[rel] = _sha256(p)
    return hashes


def write_lock(factory_root: Path, author_identity: str, commit_sha: str) -> Path:
    if author_identity != "factory-test-author[bot]":
        raise PermissionError(f"Only factory-test-author[bot] may create lock; got {author_identity}")
    hashes = compute_locked_hashes(factory_root)
    if not hashes:
        raise ValueError("Cannot lock empty contracts/ and evals/")
    lock_path = factory_root / "platform" / "locks" / "lock.json"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": "metafactory/test-lock/v1",
        "author_identity": author_identity,
        "commit_sha": commit_sha,
        "locked_dirs": list(LOCKED_DIRS),
        "files": hashes,
    }
    lock_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return lock_path


def verify_lock(factory_root: Path) -> dict[str, Any]:
    """Verify current contracts/ and evals/ match lock.json byte-for-byte. Fails closed."""
    lock_path = factory_root / "platform" / "locks" / "lock.json"
    if not lock_path.exists():
        return {"passed": False, "violations": ["LOCK-000: lock.json missing (fail-closed)"]}
    record = json.loads(lock_path.read_text(encoding="utf-8"))
    if record.get("author_identity") != "factory-test-author[bot]":
        return {"passed": False, "violations": [f"LOCK-001: invalid lock author {record.get('author_identity')}"]}
    expected: dict[str, str] = record.get("files", {})
    actual = compute_locked_hashes(factory_root)
    violations: list[str] = []
    for path, exp_hash in expected.items():
        if path not in actual:
            violations.append(f"LOCK-002: locked file deleted: {path}")
        elif actual[path] != exp_hash:
            violations.append(f"LOCK-003: locked file modified: {path}")
    for path in actual:
        if path not in expected:
            violations.append(f"LOCK-004: unauthorized file added to locked path: {path}")
    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "author_identity": record["author_identity"],
        "commit_sha": record["commit_sha"],
        "file_count": len(expected),
    }


def check_write_hook(actor: str, target_rel_path: str, lock_active: bool = True) -> dict[str, Any]:
    """Edit-time hook (simulated Claude Code PreToolUse hook) blocking writes to locked paths."""
    norm = target_rel_path.removeprefix("./").lstrip("/")
    is_locked = any(norm.startswith(f"{d}/") or norm == d for d in LOCKED_DIRS)
    if lock_active and is_locked and actor != "factory-test-author[bot]":
        return {
            "allowed": False,
            "reason": f"HOOK-LOCK-001: actor '{actor}' blocked from writing locked path '{norm}'",
        }
    return {"allowed": True, "reason": "ok"}
