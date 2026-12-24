"""YAML frontmatter parser and JSON Schema validator for spec.md and manifests."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = ROOT / "policy-sim" / "schemas"


def load_schema(name: str) -> dict[str, Any]:
    path = SCHEMAS_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"FAIL-CLOSED: schema missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def parse_spec_md(spec_path: Path) -> tuple[dict[str, Any], str]:
    text = spec_path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"spec.md missing YAML frontmatter: {spec_path}")
    parts = text.split("\n---\n", 1)
    if len(parts) != 2:
        raise ValueError(f"spec.md frontmatter not terminated with ---: {spec_path}")
    fm_raw = parts[0][4:]
    body = parts[1]
    fm = yaml.safe_load(fm_raw)
    if not isinstance(fm, dict) or "spec_contract" not in fm:
        raise ValueError("spec.md frontmatter must contain 'spec_contract'")
    return fm, body


def validate_spec_contract(spec_contract: dict[str, Any]) -> None:
    schema = load_schema("spec-contract-v1.schema.json")
    jsonschema.validate(instance=spec_contract, schema=schema)


def validate_manifest(manifest: dict[str, Any]) -> None:
    schema = load_schema("factory-manifest-v1.schema.json")
    jsonschema.validate(instance=manifest, schema=schema)


def validate_verify_report(report: dict[str, Any]) -> None:
    schema = load_schema("verify-report-v1.schema.json")
    jsonschema.validate(instance=report, schema=schema)


def check_prose_eval_consistency(spec_contract: dict[str, Any], prose_body: str) -> list[str]:
    """Verify every eval ID in spec.yaml appears in the prose Acceptance criteria section."""
    errors: list[str] = []
    # Extract Acceptance criteria section if present, else check full body
    m = re.search(r"(?im)^##\s+Acceptance criteria\b.*?(?=^##\s+|\Z)", prose_body, flags=re.DOTALL)
    section = m.group(0) if m else prose_body
    for ev in spec_contract.get("evals", []):
        eid = ev["id"]
        if eid not in section:
            errors.append(f"Eval ID '{eid}' in spec.yaml is not referenced in prose Acceptance criteria")
    return errors
