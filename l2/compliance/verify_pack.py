"""Compliance evidence pack verifier (recomputes SHA-256 + evaluates compliance.rego)."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "policy-sim") not in sys.path:
    sys.path.insert(0, str(ROOT / "policy-sim"))

from lib.opa_client import opa_eval


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_evidence_pack(pack_dir: Path, opa_bin: str | Path | None = None) -> dict[str, Any]:
    manifest_path = pack_dir / "evidence-pack-manifest.json"
    manifest_present = manifest_path.exists()
    manifest_hashes: dict[str, str] = {}
    factory_name = ""
    profile = ""
    signing_mode = "unsigned-local"

    if manifest_present:
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_hashes = m.get("artifacts") or {}
        factory_name = m.get("factory_name", "")
        profile = m.get("domain_profile", "")
        signing_mode = m.get("signing_mode", "unsigned-local")

    actual_files = sorted(
        p.name for p in pack_dir.iterdir()
        if p.is_file() and p.name != "evidence-pack-manifest.json"
    ) if pack_dir.exists() else []

    recomputed = {name: _sha256_file(pack_dir / name) for name in actual_files}
    unlisted = sorted(set(actual_files) - set(manifest_hashes.keys())) if manifest_present else []

    gate_approvals: dict[str, Any] = {}
    ga_path = pack_dir / "gate-approvals.json"
    if ga_path.exists():
        raw_ga = json.loads(ga_path.read_text(encoding="utf-8"))
        gate_approvals = {k: bool(v.get("approved")) if isinstance(v, dict) else bool(v) for k, v in raw_ga.items()}

    opa_input = {
        "factory_name": factory_name,
        "profile": profile,
        "manifest_present": manifest_present,
        "signing_mode": signing_mode,
        "present_artifacts": actual_files,
        "manifest_hashes": manifest_hashes,
        "recomputed_hashes": recomputed,
        "unlisted_files": unlisted,
        "gate_approvals": gate_approvals,
    }
    denies = opa_eval("data.metafactory.compliance.deny", opa_input, opa_bin=opa_bin) or []
    return {
        "passed": len(denies) == 0,
        "violations": sorted(denies),
        "artifact_count": len(actual_files),
        "unlisted_files": unlisted,
    }
