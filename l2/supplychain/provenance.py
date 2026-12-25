"""SLSA v1.2 Build Level 3 provenance manifest scaffold (cosign signing simulated as unsigned-local)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def generate_slsa_provenance(
    factory_name: str,
    blueprint_name: str,
    blueprint_version: str,
    blueprint_digest: str,
    tree_sha256: str,
    out_path: Path,
    timestamp: str = "2026-12-25T00:00:00Z",
) -> dict[str, Any]:
    prov = {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": [
            {
                "name": f"factory-{factory_name}",
                "digest": {"sha256": tree_sha256},
            }
        ],
        "predicateType": "https://slsa.dev/provenance/v1.2",
        "predicate": {
            "buildDefinition": {
                "buildType": "https://breakthruventures.ai/meta-factory/copier-stamp/v1",
                "externalParameters": {
                    "blueprint_name": blueprint_name,
                    "blueprint_version": blueprint_version,
                    "blueprint_digest": blueprint_digest,
                },
            },
            "runDetails": {
                "builder": {"id": "https://breakthruventures.ai/meta-factory/l2-local-builder"},
                "metadata": {"startedOn": timestamp, "finishedOn": timestamp},
            },
        },
        "signing": {
            "status": "unsigned-local",
            "tool": "cosign-simulated",
            "note": "Real Sigstore cosign keyless OIDC signing deferred until live CI/cosign is installed.",
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    return prov
