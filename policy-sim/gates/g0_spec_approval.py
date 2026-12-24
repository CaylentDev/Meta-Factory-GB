"""Gate G0: Spec schema, prose consistency, manifest/spec OPA policies, and required human approvals."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from lib.frontmatter import (
    check_prose_eval_consistency,
    parse_spec_md,
    validate_manifest,
    validate_spec_contract,
)
from lib.opa_client import opa_eval


def run_g0(
    manifest_path: Path,
    spec_path: Path,
    approvals_path: Path,
    spec_commit_sha: str,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    violations: list[str] = []

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    try:
        validate_manifest(manifest)
    except jsonschema.ValidationError as exc:
        violations.append(f"SCHEMA-MANIFEST: {exc.message}")

    try:
        fm, body = parse_spec_md(spec_path)
        spec_contract = fm["spec_contract"]
        validate_spec_contract(spec_contract)
    except (ValueError, jsonschema.ValidationError) as exc:
        return {"gate": "G0", "passed": False, "violations": [f"SCHEMA-SPEC: {exc}"]}

    violations.extend(check_prose_eval_consistency(spec_contract, body))

    # Real OPA: manifest rules (incl. regulated + masked ban, separation of duties)
    manifest_denies = opa_eval("data.metafactory.manifest.deny", manifest, opa_bin=opa_bin) or []
    violations.extend(sorted(manifest_denies))

    # Real OPA: spec rules (incl. classification ceiling on inputs & outputs)
    spec_denies = opa_eval(
        "data.metafactory.spec.deny",
        {"manifest": manifest, "spec_contract": spec_contract},
        opa_bin=opa_bin,
    ) or []
    violations.extend(sorted(spec_denies))

    # Real OPA: G0 approvals (spec_owner + every flagged_concerns policy owner, bound to SHA, no bots)
    approvals_data = json.loads(approvals_path.read_text(encoding="utf-8")) if approvals_path.exists() else {"approvals": []}
    appr_input = {
        "required_spec_owner": manifest["spec"]["governance"]["approvers"]["spec_owner"],
        "flagged_concerns": spec_contract.get("flagged_concerns", []),
        "spec_commit_sha": spec_commit_sha,
        "approvals": approvals_data.get("approvals", []),
    }
    g0_denies = opa_eval("data.metafactory.approvals.deny_g0", appr_input, opa_bin=opa_bin) or []
    violations.extend(sorted(g0_denies))

    return {
        "gate": "G0",
        "passed": len(violations) == 0,
        "violations": violations,
        "spec_commit_sha": spec_commit_sha,
    }
