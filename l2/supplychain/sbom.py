"""CycloneDX 1.6 SBOM generator with SHA-256 digests for generated child factories."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def generate_factory_sbom(
    factory_root: Path,
    factory_name: str,
    blueprint_version: str,
    out_path: Path,
    timestamp: str = "2026-12-25T00:00:00Z",
) -> dict[str, Any]:
    components: list[dict[str, Any]] = []
    hasher = hashlib.sha256()
    for p in sorted(factory_root.rglob("*")):
        if not p.is_file():
            continue
        if ".git" in p.parts or "__pycache__" in p.parts or p.suffix == ".pyc":
            continue
        rel = p.relative_to(factory_root).as_posix()
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        hasher.update(f"{rel}:{digest}\n".encode("utf-8"))
        components.append({
            "type": "file",
            "name": rel,
            "hashes": [{"alg": "SHA-256", "content": digest}],
        })
    tree_digest = hasher.hexdigest()
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "timestamp": timestamp,
            "component": {
                "type": "application",
                "name": f"factory-{factory_name}",
                "version": blueprint_version,
                "hashes": [{"alg": "SHA-256", "content": tree_digest}],
            },
        },
        "components": components,
        "signature": "unsigned-local",
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")
    return sbom
