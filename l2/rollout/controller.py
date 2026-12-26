"""4-Ring Canary Rollout Controller & Rollback using real copier update + real OPA rollout.rego."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "policy-sim", ROOT / "l2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from generator.stamp import get_copier_bin, run_handover_smoke
from generator.upgrade import run_copier_update
from lib.opa_client import opa_eval


def _git(repo: Path, *args: str) -> str:
    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "Meta-Factory Rollout Controller")
    env.setdefault("GIT_AUTHOR_EMAIL", "rollout@breakthruventures.ai")
    env.setdefault("GIT_COMMITTER_NAME", "Meta-Factory Rollout Controller")
    env.setdefault("GIT_COMMITTER_EMAIL", "rollout@breakthruventures.ai")
    return subprocess.run(["git", *args], cwd=str(repo), env=env, capture_output=True, text=True, check=True).stdout.strip()


def promote_ring(
    fleet: list[dict[str, Any]],
    ring_status: dict[str, dict[str, Any]],
    target_ring: str,
    target_ref: str,
    target_version: str,
    release_eligible: bool,
    required_soak_runs: int = 1,
    ring3_policy_owner_signed_off: bool = False,
    copier_bin: str | Path | None = None,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    """
    fleet items: { "factory_id": str, "ring": str, "profile": str, "path": Path }
    """
    inp = {
        "release_eligible": release_eligible,
        "target_ring": target_ring,
        "ring_status": ring_status,
        "required_soak_runs": required_soak_runs,
        "ring3_policy_owner_signed_off": ring3_policy_owner_signed_off,
    }
    denies = opa_eval("data.metafactory.rollout.deny", inp, opa_bin=opa_bin) or []
    if denies:
        return {"ring": target_ring, "passed": False, "violations": sorted(denies), "factories": []}

    cohort = [f for f in fleet if f["ring"] == target_ring]
    factory_results: list[dict[str, Any]] = []
    all_green = True

    for f in cohort:
        fdir = Path(f["path"])
        up = run_copier_update(
            fdir,
            target_ref=target_ref,
            dry_run=False,
            extra_data={"blueprint_version": target_version},
            copier_bin=copier_bin,
        )
        smoke = run_handover_smoke(fdir, f["profile"]) if up["passed"] else {"passed": False}
        ok = bool(up["passed"] and smoke.get("passed"))
        if ok:
            _git(fdir, "add", ".")
            # Commit upgrade PR equivalent if anything changed
            st = _git(fdir, "status", "--porcelain")
            if st:
                _git(fdir, "commit", "-m", f"chore(l2-rollout): upgrade blueprint to {target_ref}")
        else:
            all_green = False
        factory_results.append({
            "factory_id": f["factory_id"],
            "upgrade_passed": up["passed"],
            "smoke_passed": bool(smoke.get("passed")),
            "passed": ok,
        })

    ring_status[target_ring] = {
        "upgraded": True,
        "green": all_green,
        "consecutive_green_runs": required_soak_runs if all_green else 0,
        "version": target_version,
    }
    return {
        "ring": target_ring,
        "target_ref": target_ref,
        "passed": all_green,
        "violations": [] if all_green else [f"ROLL-SMOKE: one or more factories failed in {target_ring}"],
        "factories": factory_results,
    }


def rollback_factories(
    factories: list[dict[str, Any]],
    previous_ref: str,
    previous_version: str,
    copier_bin: str | Path | None = None,
) -> dict[str, Any]:
    """Rollback by applying copier recopy pinned to the previous immutable blueprint version."""
    copier_exe = get_copier_bin(copier_bin)
    results: list[dict[str, Any]] = []
    all_ok = True
    for f in factories:
        fdir = Path(f["path"])
        cmd = [
            str(copier_exe), "recopy", "--defaults", "--overwrite", "--trust",
            "--skip-answered", "--vcs-ref", previous_ref,
            "-d", f"blueprint_version={previous_version}",
            str(fdir),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        up = {"passed": proc.returncode == 0, "stderr": proc.stderr}
        lock_cfg = yaml.safe_load((fdir / ".factory-lock.yaml").read_text(encoding="utf-8"))
        ans_cfg = yaml.safe_load((fdir / ".copier-answers.yml").read_text(encoding="utf-8"))
        ver_match = (
            str(lock_cfg["blueprint"]["version"]) == previous_version
            and str(ans_cfg.get("_commit")) == previous_ref
        )
        ok = bool(up["passed"] and ver_match)
        if ok:
            _git(fdir, "add", ".")
            if _git(fdir, "status", "--porcelain"):
                _git(fdir, "commit", "-m", f"revert(l2-rollback): pin blueprint back to {previous_ref}")
        else:
            all_ok = False
        results.append({
            "factory_id": f["factory_id"],
            "rolled_back_to": previous_ref,
            "lock_version": lock_cfg["blueprint"]["version"],
            "answers_commit": ans_cfg.get("_commit"),
            "passed": ok,
        })
    return {"passed": all_ok, "previous_ref": previous_ref, "factories": results}
