"""Human gate: named release-manager authorization for prod + shadow promotion + snapshot rollback."""
from __future__ import annotations

import importlib.util
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import yaml

from lib.opa_client import opa_eval


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def authorize_and_promote_prod(
    manifest_path: Path,
    factory_root: Path,
    prod_base: Path,
    approvals_path: Path,
    commit_sha: str,
    merged_to_main: bool,
    entrypoint: str = "cli",
    claim_date: str = "2027-01-12",
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    """Covers both CLI and CI/MCP-style entrypoints with the exact same OPA production gate."""
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    appr_data = json.loads(approvals_path.read_text(encoding="utf-8")) if approvals_path.exists() else {"approvals": []}

    inp = {
        "merged_to_main": merged_to_main,
        "risk_tier": manifest["spec"]["governance"]["risk_tier"],
        "required_code_owner": manifest["spec"]["governance"]["approvers"]["code_owners"],
        "required_release_manager": manifest["spec"]["governance"]["approvers"]["release_manager"],
        "commit_sha": commit_sha,
        "approvals": appr_data.get("approvals", []),
    }
    denies = opa_eval("data.metafactory.approvals.deny_prod", inp, opa_bin=opa_bin) or []
    if denies:
        return {
            "gate": "HUMAN_PROD",
            "entrypoint": entrypoint,
            "passed": False,
            "violations": sorted(denies),
            "promoted": False,
        }

    current_dir = prod_base / "current"
    shadow_dir = prod_base / "shadow"
    snaps_dir = prod_base / "snapshots"
    for d in (current_dir, shadow_dir, snaps_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Dry-run / shadow mode (Section 4.5 Step 8)
    shadow_db = shadow_dir / f"shadow_{commit_sha[:12]}.duckdb"
    if shadow_db.exists():
        shadow_db.unlink()
    runner = _load_module(factory_root / "pipelines" / "run.py", "pipeline_run_prod_shadow")
    runner.run_pipeline(
        factory_root=factory_root,
        db_path=shadow_db,
        claim_date=claim_date,
        run_env="prod-shadow",
        commit_sha=commit_sha,
    )

    con_s = duckdb.connect(str(shadow_db), read_only=True)
    shadow_rows = con_s.execute("SELECT COUNT(*) FROM claims_enriched").fetchone()[0]
    con_s.close()
    if shadow_rows == 0:
        return {
            "gate": "HUMAN_PROD",
            "entrypoint": entrypoint,
            "passed": False,
            "violations": ["PROD-SHADOW-001: shadow table produced 0 rows"],
            "promoted": False,
        }

    # 2. Save snapshot before switching consumers (Iceberg snapshot time-travel stand-in)
    reg_path = prod_base / "snapshots.json"
    registry: list[dict[str, Any]] = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.exists() else []
    snap_id = f"snap-{len(registry) + 1:04d}-{commit_sha[:8]}"
    snap_db = snaps_dir / f"{snap_id}.duckdb"
    shutil.copy2(shadow_db, snap_db)

    # 3. Switch production consumer pointer
    current_db = current_dir / "prod.duckdb"
    shutil.copy2(snap_db, current_db)
    registry.append({
        "snapshot_id": snap_id,
        "commit_sha": commit_sha,
        "db_path": str(snap_db),
        "rows": shadow_rows,
        "promoted_at": datetime.now(timezone.utc).isoformat(),
        "entrypoint": entrypoint,
    })
    reg_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")

    return {
        "gate": "HUMAN_PROD",
        "entrypoint": entrypoint,
        "passed": True,
        "violations": [],
        "promoted": True,
        "snapshot_id": snap_id,
        "shadow_rows": shadow_rows,
    }


def rollback_prod_snapshot(prod_base: Path, target_snapshot_id: str) -> dict[str, Any]:
    reg_path = prod_base / "snapshots.json"
    if not reg_path.exists():
        return {"passed": False, "violations": ["ROLLBACK-001: no snapshots registry"]}
    registry = json.loads(reg_path.read_text(encoding="utf-8"))
    match = next((s for s in registry if s["snapshot_id"] == target_snapshot_id), None)
    if not match:
        return {"passed": False, "violations": [f"ROLLBACK-002: snapshot '{target_snapshot_id}' not found"]}
    snap_db = Path(match["db_path"])
    current_db = prod_base / "current" / "prod.duckdb"
    shutil.copy2(snap_db, current_db)
    return {
        "passed": True,
        "restored_snapshot_id": target_snapshot_id,
        "restored_commit_sha": match["commit_sha"],
        "restored_rows": match["rows"],
    }
