"""Fast-tier PR-blocking reference-factory regression evals (Section 5.4)."""
from __future__ import annotations

import copy
import os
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

from evals.affected_profiles import detect_affected_profiles, get_enabled_profiles
from generator.stamp import CopierUnavailableError, compute_blueprint_digest, stamp_factory, validate_manifest_l2
from lib.opa_client import OpaUnavailableError
from generator.upgrade import run_copier_update


def _git(repo: Path, *args: str) -> None:
    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "Meta-Factory Local")
    env.setdefault("GIT_AUTHOR_EMAIL", "factory@breakthruventures.ai")
    env.setdefault("GIT_COMMITTER_NAME", "Meta-Factory Local")
    env.setdefault("GIT_COMMITTER_EMAIL", "factory@breakthruventures.ai")
    subprocess.run(["git", *args], cwd=str(repo), env=env, capture_output=True, text=True, check=True)


def run_fast_tier(
    blueprint_repo: Path,
    candidate_ref: str,
    previous_ref: str,
    changed_paths: list[str],
    copier_bin: str | Path | None = None,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    profiles_cfg = yaml.safe_load((ROOT / "reference-factories" / "profiles.yaml").read_text(encoding="utf-8"))
    enabled = get_enabled_profiles()
    det = detect_affected_profiles(changed_paths)
    candidate_digest = compute_blueprint_digest(blueprint_repo)

    violations: list[str] = []
    profile_results: dict[str, Any] = {}

    with tempfile.TemporaryDirectory(prefix="mf_fast_") as tmp_s:
        tmp = Path(tmp_s)

        be_m = yaml.safe_load((ROOT / profiles_cfg["profiles"]["batch-elt"]["benchmark_manifest"]).read_text(encoding="utf-8"))
        bad_m = copy.deepcopy(be_m)
        bad_m["spec"]["governance"]["data_classification"] = "regulated"
        bad_m["spec"]["targets"]["staging_data"] = "masked"
        neg_val = validate_manifest_l2(bad_m, opa_bin=opa_bin)
        if neg_val["passed"]:
            violations.append("FAST-NEG-001: non-compliant regulated+masked manifest was unexpectedly accepted")

        for prof in enabled:
            m_path = ROOT / profiles_cfg["profiles"][prof]["benchmark_manifest"]
            cand_dir = tmp / f"cand-{prof}"
            try:
                rec = stamp_factory(
                    m_path, cand_dir,
                    blueprint_src=blueprint_repo,
                    blueprint_ref=candidate_ref,
                    copier_bin=copier_bin,
                    opa_bin=opa_bin,
                )
            except (CopierUnavailableError, OpaUnavailableError):
                raise
            except Exception as exc:
                rec = {"passed": False, "violations": [f"{type(exc).__name__}: {exc}"]}
            if not rec.get("passed"):
                violations.append(f"FAST-STAMP-FAIL[{prof}]: {rec.get('violations') or rec.get('smoke_test')}")

            prev_dir = tmp / f"prev-{prof}"
            prev_rec = stamp_factory(
                m_path, prev_dir,
                blueprint_src=blueprint_repo,
                blueprint_ref=previous_ref,
                copier_bin=copier_bin,
                opa_bin=opa_bin,
            )
            dry_ok = False
            if prev_rec.get("passed"):
                _git(prev_dir, "init", "-b", "main")
                _git(prev_dir, "add", ".")
                _git(prev_dir, "commit", "-m", f"pin {previous_ref}")
                dry = run_copier_update(prev_dir, target_ref=candidate_ref, dry_run=True, copier_bin=copier_bin)
                dry_ok = (dry["returncode"] == 0) and (not dry["files_changed_on_disk"])
                if not dry_ok:
                    violations.append(f"FAST-DRYRUN-FAIL[{prof}]: copier update dry-run failed")

            profile_results[prof] = {
                "stamped_and_smoke_passed": bool(rec.get("passed")),
                "dry_run_passed": dry_ok,
                "affected": prof in det["profiles"],
                "benchmark_runs_executed": det["runs_per_profile"] if prof in det["profiles"] else 0,
            }

    return {
        "tier": "fast",
        "candidate_ref": candidate_ref,
        "candidate_digest": candidate_digest,
        "affected_detection": det,
        "profile_results": profile_results,
        "violations": violations,
        "passed": len(violations) == 0,
    }
