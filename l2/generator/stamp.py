"""L2 Copier Blueprint Scaffolder (Day 1: copier copy) + Contract A Provisioning Record."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[2]
POLICY_SIM = ROOT / "policy-sim"
if str(POLICY_SIM) not in sys.path:
    sys.path.insert(0, str(POLICY_SIM))
if str(ROOT / "l2") not in sys.path:
    sys.path.insert(0, str(ROOT / "l2"))

from infra.render import render_network_policy_input
from lib.frontmatter import validate_manifest
from lib.opa_client import opa_eval
from supplychain.provenance import generate_slsa_provenance
from supplychain.sbom import generate_factory_sbom

DEFAULT_COPIER_BIN = ROOT / ".venv" / "bin" / "copier"
BLUEPRINT_DIR = ROOT / "l2" / "blueprint"


class CopierUnavailableError(RuntimeError):
    """Raised when the Copier CLI is missing or not executable (fail-closed)."""


def get_copier_bin(copier_bin: str | Path | None = None) -> Path:
    candidate = Path(copier_bin) if copier_bin is not None else DEFAULT_COPIER_BIN
    if not candidate.exists() or not os.access(candidate, os.X_OK):
        raise CopierUnavailableError(f"FAIL-CLOSED: copier binary not found or not executable at {candidate}")
    return candidate


def copier_version(copier_bin: str | Path | None = None) -> str:
    bin_path = get_copier_bin(copier_bin)
    proc = subprocess.run([str(bin_path), "--version"], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise CopierUnavailableError(f"FAIL-CLOSED: copier --version failed: {proc.stderr.strip()}")
    return proc.stdout.strip().splitlines()[0]


def compute_blueprint_digest(blueprint_dir: Path = BLUEPRINT_DIR) -> str:
    h = hashlib.sha256()
    for p in sorted(blueprint_dir.rglob("*")):
        if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts:
            rel = p.relative_to(blueprint_dir).as_posix()
            h.update(f"{rel}:{hashlib.sha256(p.read_bytes()).hexdigest()}\n".encode("utf-8"))
    return f"sha256:{h.hexdigest()}"


def validate_manifest_l2(manifest: dict[str, Any], opa_bin: str | Path | None = None) -> dict[str, Any]:
    violations: list[str] = []
    try:
        validate_manifest(manifest)
    except jsonschema.ValidationError as exc:
        violations.append(f"SCHEMA-MANIFEST: {exc.message}")
        return {"passed": False, "violations": violations}

    d0 = opa_eval("data.metafactory.manifest.deny", manifest, opa_bin=opa_bin) or []
    d1 = opa_eval("data.metafactory.manifest_phase1.deny", manifest, opa_bin=opa_bin) or []
    violations.extend(sorted(set(d0) | set(d1)))
    return {"passed": len(violations) == 0, "violations": violations}


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_handover_smoke(factory_root: Path, profile: str) -> dict[str, Any]:
    # 1. Generate synthetic fixtures
    gen_mod = _load_module(factory_root / "platform" / "fixture-generator" / "generate.py", f"gen_{profile}")
    fix_info = gen_mod.generate_fixtures(factory_root)

    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        if profile == "batch-elt":
            runner = _load_module(factory_root / "pipelines" / "run.py", "smoke_batch_elt")
            db_path = tmp / "smoke.duckdb"
            run_info = runner.run_pipeline(
                factory_root=factory_root,
                db_path=db_path,
                claim_date="2027-01-12",
                lineage_dir=tmp / "lineage",
                log_path=tmp / "smoke.log",
                run_env="smoke",
                commit_sha="handover",
            )
            passed = run_info["rows_written"] == 100
            return {"profile": profile, "passed": passed, "fixtures": fix_info, "run_info": run_info}

        if profile == "rag-agent":
            runner = _load_module(factory_root / "pipelines" / "rag" / "run.py", "smoke_rag_agent")
            log_path = tmp / "rag_smoke.log"
            run_info = runner.run_rag_pipeline(
                factory_root=factory_root,
                out_dir=tmp / "out",
                lineage_dir=tmp / "lineage",
                log_path=log_path,
            )
            answers = json.loads(Path(run_info["answers_path"]).read_text(encoding="utf-8"))
            queries = json.loads((factory_root / "fixtures" / "queries.json").read_text(encoding="utf-8"))
            log_text = log_path.read_text(encoding="utf-8")

            eval_scores: dict[str, Any] = {}
            all_ok = True
            for ev_rel in (
                "evals/rag/rag_retrieval_recall.py",
                "evals/rag/rag_answer_faithfulness.py",
                "evals/rag/rag_citation_accuracy.py",
                "evals/pii/pii_no_sensitive_in_context_or_answer.py",
            ):
                ev_mod = _load_module(factory_root / ev_rel, f"rag_ev_{Path(ev_rel).stem}")
                res = ev_mod.evaluate(answers=answers, queries=queries, log_text=log_text)
                eval_scores[res["id"]] = res
                if not res.get("passed"):
                    all_ok = False
            return {
                "profile": profile,
                "passed": all_ok and run_info["queries_answered"] == len(queries),
                "fixtures": fix_info,
                "run_info": run_info,
                "eval_scores": eval_scores,
            }

    return {"profile": profile, "passed": False, "error": f"unknown profile {profile}"}


def check_supplychain_and_governance(
    factory_root: Path,
    manifest: dict[str, Any],
    ruleset_path: Path | None = None,
    network_policy_path: Path | None = None,
    gateway_path: Path | None = None,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    # 1. Extract workflow uses: lines
    wf_refs = []
    wf_dir = factory_root / ".github" / "workflows"
    if wf_dir.exists():
        for wf in sorted(wf_dir.glob("*.yml")):
            for line in wf.read_text(encoding="utf-8").splitlines():
                m = re.search(r"uses:\s*(\S+)", line)
                if m:
                    wf_refs.append({"file": wf.name, "uses": m.group(1)})

    # 2. Parse CODEOWNERS protected paths
    co_paths = []
    co_file = factory_root / ".github" / "CODEOWNERS"
    if co_file.exists():
        for line in co_file.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                co_paths.append(s.split()[0])

    # 3. Load Org Ruleset
    rs_file = ruleset_path or (ROOT / "policy-sim" / "rulesets" / "child-factory-protected-paths.ruleset.json")
    ruleset = json.loads(rs_file.read_text(encoding="utf-8"))
    rego_protected = [
        ".factory-lock.yaml", ".copier-answers.yml", "REVIEW.md", "bands.yaml",
        ".claude/settings.json", ".claude/skills/", ".claude/agents/",
        ".github/CODEOWNERS", ".github/workflows/", "platform/", "infra/", "devcontainer.json",
    ]

    sc_denies = opa_eval(
        "data.metafactory.supplychain.deny",
        {
            "workflow_refs": wf_refs,
            "ruleset_protected_paths": ruleset.get("protected_paths", []),
            "codeowners_protected_paths": co_paths,
            "rego_protected_paths": rego_protected,
        },
        opa_bin=opa_bin,
    ) or []

    # 4. NetworkPolicy static check
    np_file = network_policy_path or (ROOT / "l2" / "infra" / "k8s" / "staging-networkpolicy.yaml")
    net_inp = render_network_policy_input([np_file], environment="staging")
    net_denies = opa_eval("data.metafactory.network.deny", net_inp, opa_bin=opa_bin) or []

    # 5. Gateway ZDR/DLP check
    gw_file = gateway_path or (ROOT / "l2" / "gateway" / "model-gateway.yaml")
    gw_cfg = yaml.safe_load(gw_file.read_text(encoding="utf-8"))
    gw_denies = opa_eval(
        "data.metafactory.gateway.deny",
        {
            "data_classification": manifest["spec"]["governance"]["data_classification"],
            "gateway": gw_cfg["spec"],
        },
        opa_bin=opa_bin,
    ) or []

    all_denies = sorted(sc_denies) + sorted(net_denies) + sorted(gw_denies)
    return {
        "passed": len(all_denies) == 0,
        "supplychain_denies": sorted(sc_denies),
        "network_denies": sorted(net_denies),
        "gateway_denies": sorted(gw_denies),
        "violations": all_denies,
    }


def stamp_factory(
    manifest_path: Path,
    dest_dir: Path,
    blueprint_src: Path = BLUEPRINT_DIR,
    blueprint_ref: str | None = None,
    copier_bin: str | Path | None = None,
    opa_bin: str | Path | None = None,
) -> dict[str, Any]:
    """Validate manifest, run real copier copy, run smoke test, emit SBOM + provenance + Contract A record."""
    copier_exe = get_copier_bin(copier_bin)
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    val = validate_manifest_l2(manifest, opa_bin=opa_bin)
    if not val["passed"]:
        return {"passed": False, "stage": "manifest_validation", "violations": val["violations"]}

    meta = manifest["metadata"]
    spec = manifest["spec"]
    gov = spec["governance"]
    appr = gov["approvers"]
    bp_digest = compute_blueprint_digest(blueprint_src)

    answers = {
        "factory_name": meta["name"],
        "owner": meta["owner"],
        "cost_center": meta["cost_center"],
        "domain_profile": spec["domain_profile"],
        "data_classification": gov["data_classification"],
        "risk_tier": gov["risk_tier"],
        "staging_data": spec["targets"]["staging_data"],
        "blueprint_name": spec["blueprint"]["name"],
        "blueprint_version": spec["blueprint"]["version"],
        "blueprint_digest": bp_digest,
        "spec_owner": appr["spec_owner"],
        "policy_owner": appr["policy_owners"][0],
        "code_owners": appr["code_owners"],
        "release_manager": appr["release_manager"],
    }

    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    cmd = [str(copier_exe), "copy", "--defaults", "--overwrite", "--trust"]
    if blueprint_ref:
        cmd.extend(["--vcs-ref", blueprint_ref])
    for k, v in answers.items():
        cmd.extend(["-d", f"{k}={v}"])
    cmd.extend([str(blueprint_src), str(dest_dir)])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return {"passed": False, "stage": "copier_copy", "violations": [f"COPIER-001: {proc.stderr.strip()}"]}

    # Copy factory-manifest.yaml verbatim into stamped factory
    shutil.copy2(manifest_path, dest_dir / "factory-manifest.yaml")

    # Run handover smoke test
    smoke = run_handover_smoke(dest_dir, spec["domain_profile"])

    # Run governance & supply-chain checks
    gov_report = check_supplychain_and_governance(dest_dir, manifest, opa_bin=opa_bin)

    # Emit CycloneDX SBOM & SLSA v1.2 provenance outside child repo (provisioning artifacts)
    prov_dir = dest_dir.parent / f"{dest_dir.name}-provisioning"
    prov_dir.mkdir(parents=True, exist_ok=True)
    sbom = generate_factory_sbom(dest_dir, meta["name"], spec["blueprint"]["version"], prov_dir / "sbom.cdx.json")
    tree_sha = sbom["metadata"]["component"]["hashes"][0]["content"]
    provenance = generate_slsa_provenance(
        factory_name=meta["name"],
        blueprint_name=spec["blueprint"]["name"],
        blueprint_version=spec["blueprint"]["version"],
        blueprint_digest=bp_digest,
        tree_sha256=tree_sha,
        out_path=prov_dir / "slsa-provenance.json",
    )

    passed = smoke["passed"] and gov_report["passed"]
    record = {
        "schema": "metafactory/provisioning-record/v1",
        "factory_name": f"factory-{meta['name']}",
        "domain_profile": spec["domain_profile"],
        "blueprint": {"name": spec["blueprint"]["name"], "version": spec["blueprint"]["version"], "digest": bp_digest},
        "dest_dir": str(dest_dir),
        "smoke_test": smoke,
        "policy_report": gov_report,
        "sbom_path": str(prov_dir / "sbom.cdx.json"),
        "provenance_path": str(prov_dir / "slsa-provenance.json"),
        "tree_sha256": tree_sha,
        "passed": passed,
    }
    (prov_dir / "provisioning-record.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record
