"""Human gate: code-owner approval to merge verified PR branch to main (after G5)."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import yaml

from lib.opa_client import opa_eval


def run_human_merge_gate(
    manifest_path: Path,
    release_record_path: Path,
    approvals_path: Path,
    commit_sha: str,
    repo_dir: Path | None = None,
    pr_branch: str | None = None,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    rel_rec = json.loads(release_record_path.read_text(encoding="utf-8")) if release_record_path.exists() else {}
    appr_data = json.loads(approvals_path.read_text(encoding="utf-8")) if approvals_path.exists() else {"approvals": []}

    g5_passed = bool(rel_rec.get("passed") and rel_rec.get("pr_branch_commit_sha") == commit_sha)
    inp = {
        "g5_passed": g5_passed,
        "required_code_owner": manifest["spec"]["governance"]["approvers"]["code_owners"],
        "commit_sha": commit_sha,
        "approvals": appr_data.get("approvals", []),
    }
    denies = opa_eval("data.metafactory.approvals.deny_merge", inp, opa_bin=opa_bin) or []
    if denies:
        return {"gate": "HUMAN_MERGE", "passed": False, "violations": sorted(denies), "merged": False}

    merged = False
    if repo_dir and pr_branch:
        env = os.environ.copy()
        env.setdefault("GIT_AUTHOR_NAME", "Meta-Factory Human Gate")
        env.setdefault("GIT_AUTHOR_EMAIL", "release@breakthruventures.ai")
        env.setdefault("GIT_COMMITTER_NAME", "Meta-Factory Human Gate")
        env.setdefault("GIT_COMMITTER_EMAIL", "release@breakthruventures.ai")
        subprocess.run(["git", "checkout", "main"], cwd=str(repo_dir), env=env, check=True, capture_output=True)
        subprocess.run(
            ["git", "merge", "--no-ff", pr_branch, "-m", f"Merge {pr_branch} ({commit_sha[:12]}) after G5 + human approval"],
            cwd=str(repo_dir),
            env=env,
            check=True,
            capture_output=True,
        )
        merged = True

    return {"gate": "HUMAN_MERGE", "passed": True, "violations": [], "merged": merged, "commit_sha": commit_sha}
