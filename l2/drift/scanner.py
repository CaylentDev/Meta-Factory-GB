"""Fleet drift scanner comparing each child factory's lock files & protected paths against its pinned blueprint."""
from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "policy-sim", ROOT / "l2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from generator.stamp import get_copier_bin

PROTECTED_CHECK_PATHS = (
    "REVIEW.md",
    "bands.yaml",
    ".claude/settings.json",
    ".claude/skills",
    ".claude/agents",
    ".github/CODEOWNERS",
    ".github/workflows",
    "devcontainer.json",
)


def _hash_tree(root: Path, rel_paths: tuple[str, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    for rp in rel_paths:
        p = root / rp
        if p.is_file():
            out[rp] = hashlib.sha256(p.read_bytes()).hexdigest()
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def scan_factory_drift(
    factory_id: str,
    factory_dir: Path,
    blueprint_repo: Path,
    expected_ring_version: str,
    copier_bin: str | Path | None = None,
) -> dict[str, Any]:
    copier_exe = get_copier_bin(copier_bin)
    findings: list[dict[str, Any]] = []

    lock_path = factory_dir / ".factory-lock.yaml"
    ans_path = factory_dir / ".copier-answers.yml"

    if not lock_path.exists():
        findings.append({"code": "missing_lock", "detail": ".factory-lock.yaml is missing"})
    if not ans_path.exists():
        findings.append({"code": "missing_lock", "detail": ".copier-answers.yml is missing"})

    if findings:
        return {
            "factory_id": factory_id,
            "drifted": True,
            "release_blocked": True,
            "findings": findings,
        }

    lock_cfg = yaml.safe_load(lock_path.read_text(encoding="utf-8"))
    ans_cfg = yaml.safe_load(ans_path.read_text(encoding="utf-8"))

    lock_ver = str(lock_cfg.get("blueprint", {}).get("version", ""))
    ans_commit = str(ans_cfg.get("_commit", ""))
    ans_ver = ans_commit.lstrip("v")

    if lock_ver != ans_ver:
        findings.append({
            "code": "lock_mismatch",
            "detail": f".factory-lock.yaml version '{lock_ver}' != .copier-answers.yml _commit '{ans_commit}'",
        })

    if lock_ver != expected_ring_version:
        findings.append({
            "code": "stale_pin",
            "detail": f"pinned version '{lock_ver}' != expected ring target '{expected_ring_version}'",
        })

    # Re-render the pinned blueprint version with the factory's own answers and compare protected paths
    with tempfile.TemporaryDirectory(prefix="mf_drift_") as tmp_s:
        ref_dir = Path(tmp_s) / "ref"
        cmd = [str(copier_exe), "copy", "--defaults", "--overwrite", "--trust", "--vcs-ref", ans_commit]
        for k, v in ans_cfg.items():
            if not k.startswith("_"):
                cmd.extend(["-d", f"{k}={v}"])
        cmd.extend([str(blueprint_repo), str(ref_dir)])
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            findings.append({"code": "render_error", "detail": proc.stderr.strip()})
        else:
            ref_hashes = _hash_tree(ref_dir, PROTECTED_CHECK_PATHS)
            live_hashes = _hash_tree(factory_dir, PROTECTED_CHECK_PATHS)
            for rel, exp_h in ref_hashes.items():
                if live_hashes.get(rel) != exp_h:
                    findings.append({
                        "code": "unauthorized_drift",
                        "path": rel,
                        "detail": f"protected path '{rel}' hash differs from pinned blueprint {ans_commit}",
                    })

    return {
        "factory_id": factory_id,
        "pinned_version": lock_ver,
        "expected_version": expected_ring_version,
        "drifted": len(findings) > 0,
        "release_blocked": len(findings) > 0,
        "findings": findings,
    }
