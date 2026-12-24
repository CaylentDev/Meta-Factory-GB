"""Autonomous staging deploy from verified PR branch by commit SHA (D2 default)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lib.identity import DEPLOYER_BOT


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _build_artifact_and_sbom(factory_root: Path, out_dir: Path, commit_sha: str) -> dict[str, Any]:
    bundle_path = out_dir / f"claims-enrichment-{commit_sha[:12]}.tar.gz"
    files_included: list[str] = []
    with tarfile.open(bundle_path, "w:gz") as tar:
        for sub in ("pipelines", "orchestration"):
            base = factory_root / sub
            if not base.exists():
                continue
            for p in sorted(base.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                    rel = p.relative_to(factory_root).as_posix()
                    tar.add(p, arcname=rel)
                    files_included.append(rel)
    digest = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "component": {
                "name": "factory-claims-analytics/claims-enrichment",
                "version": commit_sha,
                "hashes": [{"alg": "SHA-256", "content": digest}],
            },
        },
        "components": [{"type": "file", "name": f} for f in files_included],
        "signature": "unsigned-local",
    }
    sbom_path = out_dir / "sbom.cdx.json"
    sbom_path.write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")
    return {
        "bundle_path": str(bundle_path),
        "sha256": digest,
        "sbom_path": str(sbom_path),
        "signature": "unsigned-local",
    }


def deploy_to_staging(
    factory_root: Path,
    staging_base: Path,
    commit_sha: str,
    gate_results: dict[str, dict[str, Any]],
    actor: str = DEPLOYER_BOT,
    claim_date: str = "2027-01-12",
) -> dict[str, Any]:
    violations: list[str] = []

    if actor != DEPLOYER_BOT:
        violations.append(f"DEPLOY-001: only {DEPLOYER_BOT} may deploy to staging; got '{actor}'")

    required_gates = ("G0", "G1a", "G1b", "G2", "G3", "G4")
    for g in required_gates:
        if not gate_results.get(g, {}).get("passed"):
            violations.append(f"DEPLOY-002: prerequisite gate {g} is not green")

    if violations:
        return {"gate": "STAGING_DEPLOY", "passed": False, "violations": violations}

    stage_dir = staging_base / commit_sha[:12]
    stage_dir.mkdir(parents=True, exist_ok=True)
    artifact = _build_artifact_and_sbom(factory_root, stage_dir, commit_sha)

    db_path = stage_dir / "staging.duckdb"
    lineage_dir = stage_dir / "lineage"
    lineage_dir.mkdir(parents=True, exist_ok=True)
    log_path = stage_dir / "staging_run.log"

    runner = _load_module(factory_root / "pipelines" / "run.py", "pipeline_run_staging")
    run_info = runner.run_pipeline(
        factory_root=factory_root,
        db_path=db_path,
        claim_date=claim_date,
        lineage_dir=lineage_dir,
        log_path=log_path,
        run_env="staging",
        commit_sha=commit_sha,
    )

    deploy_record = {
        "commit_sha": commit_sha,
        "actor": actor,
        "deployed_at": datetime.now(timezone.utc).isoformat(),
        "stage_dir": str(stage_dir),
        "db_path": str(db_path),
        "lineage_dir": str(lineage_dir),
        "log_path": str(log_path),
        "artifact": artifact,
        "run_info": run_info,
    }
    (stage_dir / "deploy_record.json").write_text(json.dumps(deploy_record, indent=2) + "\n", encoding="utf-8")
    return {"gate": "STAGING_DEPLOY", "passed": True, "violations": [], **deploy_record}
