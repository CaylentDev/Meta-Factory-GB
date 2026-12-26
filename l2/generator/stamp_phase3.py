"""Phase 3 L2 Copier Blueprint Scaffolder (all 5 v1.0 profiles) + Backstage & SBOM/SLSA."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "policy-sim", ROOT / "l2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from generator.stamp import (
    CopierUnavailableError,
    check_supplychain_and_governance,
    compute_blueprint_digest,
    copier_version,
    get_copier_bin,
    run_handover_smoke as run_handover_smoke_phase1,
)
from lib.frontmatter import validate_manifest
from lib.opa_client import opa_eval
from supplychain.provenance import generate_slsa_provenance
from supplychain.sbom import generate_factory_sbom

BLUEPRINT_PHASE3_DIR = ROOT / "l2" / "blueprint-phase3"
BACKSTAGE_SCHEMA_PATH = ROOT / "phase3" / "schemas" / "backstage-catalog-v1.schema.json"


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def validate_manifest_phase3(manifest: dict[str, Any], opa_bin: str | Path | None = None) -> dict[str, Any]:
    """Validate manifest using Phase 0 schema + manifest.rego + manifest_phase3.rego (all 5 profiles)."""
    violations: list[str] = []
    try:
        validate_manifest(manifest)
    except jsonschema.ValidationError as exc:
        violations.append(f"SCHEMA-MANIFEST: {exc.message}")
        return {"passed": False, "violations": violations}

    d0 = opa_eval("data.metafactory.manifest.deny", manifest, opa_bin=opa_bin) or []
    d3 = opa_eval("data.metafactory.manifest_phase3.deny", manifest, opa_bin=opa_bin) or []
    violations.extend(sorted(set(d0) | set(d3)))
    return {"passed": len(violations) == 0, "violations": violations}


def validate_backstage_descriptor(
    catalog_path: Path,
    schema_path: Path = BACKSTAGE_SCHEMA_PATH,
) -> dict[str, Any]:
    """Validate Backstage catalog-info.yaml against backstage-catalog-v1.schema.json."""
    if not schema_path.exists():
        raise FileNotFoundError(f"FAIL-CLOSED: Backstage schema missing: {schema_path}")
    if not catalog_path.exists():
        return {"passed": False, "violations": [f"BACKSTAGE-001: missing {catalog_path.name}"]}
    doc = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(instance=doc, schema=schema)
        return {"passed": True, "violations": [], "entity_name": doc["metadata"]["name"]}
    except jsonschema.ValidationError as exc:
        return {"passed": False, "violations": [f"BACKSTAGE-SCHEMA: {exc.message}"]}


def run_handover_smoke_phase3(
    factory_root: Path,
    profile: str,
    inject_defect: str | None = None,
) -> dict[str, Any]:
    """Execute synthetic fixtures, pipeline, and profile evals for any of the 5 v1.0 profiles."""
    if profile in ("batch-elt", "rag-agent"):
        return run_handover_smoke_phase1(factory_root, profile)

    gen_mod = _load_module(factory_root / "platform" / "fixture-generator" / "generate.py", f"gen_{profile}")
    fix_info = gen_mod.generate_fixtures(factory_root)

    with tempfile.TemporaryDirectory(prefix=f"mf_p3_{profile}_") as tmp_s:
        tmp = Path(tmp_s)

        if profile == "streaming":
            runner = _load_module(factory_root / "pipelines" / "streaming" / "run.py", "smoke_streaming")
            db_path = tmp / "stream.duckdb"
            dlq_path = tmp / "dlq_events.jsonl"
            log_path = tmp / "stream.log"
            run_info = runner.run_streaming_pipeline(
                factory_root=factory_root,
                db_path=db_path,
                dlq_path=dlq_path,
                lineage_dir=tmp / "lineage",
                log_path=log_path,
                inject_defect=inject_defect,
            )
            dlq_records = [json.loads(l) for l in dlq_path.read_text(encoding="utf-8").splitlines() if l.strip()]
            log_text = log_path.read_text(encoding="utf-8")
            eval_scores: dict[str, Any] = {}
            all_ok = True
            for ev_rel in (
                "evals/streaming/eval_schema_evolution.py",
                "evals/streaming/eval_dlq_routing.py",
                "evals/streaming/eval_late_events.py",
                "evals/streaming/eval_latency_slo.py",
                "evals/pii/pii_no_sensitive_in_stream_out.py",
            ):
                ev_mod = _load_module(factory_root / ev_rel, f"stream_ev_{Path(ev_rel).stem}")
                res = ev_mod.evaluate(str(db_path), dlq_records, run_info, log_text)
                eval_scores[res["id"]] = res
                if not res.get("passed"):
                    all_ok = False
            return {"profile": profile, "passed": all_ok, "fixtures": fix_info, "run_info": run_info, "eval_scores": eval_scores}

        if profile == "feature-pipeline":
            runner = _load_module(factory_root / "pipelines" / "features" / "run.py", "smoke_features")
            db_path = tmp / "features.duckdb"
            log_path = tmp / "features.log"
            run_info = runner.run_feature_pipeline(
                factory_root=factory_root,
                db_path=db_path,
                lineage_dir=tmp / "lineage",
                log_path=log_path,
                inject_defect=inject_defect,
            )
            eval_scores = {}
            all_ok = True
            for ev_rel in (
                "evals/features/eval_pit_join.py",
                "evals/features/eval_skew.py",
                "evals/features/eval_null_rate.py",
                "evals/features/eval_freshness.py",
            ):
                ev_mod = _load_module(factory_root / ev_rel, f"feat_ev_{Path(ev_rel).stem}")
                res = ev_mod.evaluate(str(db_path), run_info)
                eval_scores[res["id"]] = res
                if not res.get("passed"):
                    all_ok = False
            return {"profile": profile, "passed": all_ok, "fixtures": fix_info, "run_info": run_info, "eval_scores": eval_scores}

        if profile == "ml-training":
            runner = _load_module(factory_root / "pipelines" / "training" / "run.py", "smoke_ml")
            out_dir = tmp / "ml_out"
            log_path = tmp / "ml.log"
            run_info = runner.run_training_pipeline(
                factory_root=factory_root,
                out_dir=out_dir,
                lineage_dir=tmp / "lineage",
                log_path=log_path,
                inject_defect=inject_defect,
            )
            prev_metrics = json.loads((factory_root / "fixtures" / "previous_model_metrics.json").read_text(encoding="utf-8"))
            eval_scores = {}
            all_ok = True
            for ev_rel in (
                "evals/ml/eval_leakage_guard.py",
                "evals/ml/eval_metric_threshold.py",
                "evals/ml/eval_regression_guard.py",
                "evals/ml/eval_mlflow_lineage.py",
            ):
                ev_mod = _load_module(factory_root / ev_rel, f"ml_ev_{Path(ev_rel).stem}")
                res = ev_mod.evaluate(run_info, prev_metrics)
                eval_scores[res["id"]] = res
                if not res.get("passed"):
                    all_ok = False
            return {"profile": profile, "passed": all_ok, "fixtures": fix_info, "run_info": run_info, "eval_scores": eval_scores}

    return {"profile": profile, "passed": False, "error": f"unknown profile {profile}"}


def stamp_factory_phase3(
    manifest_path: Path,
    dest_dir: Path,
    blueprint_src: Path = BLUEPRINT_PHASE3_DIR,
    blueprint_ref: str | None = None,
    copier_bin: str | Path | None = None,
    opa_bin: str | Path | None = None,
    inject_defect: str | None = None,
) -> dict[str, Any]:
    """Validate manifest with Phase 3 policy, run real copier copy, run smoke/evals, validate Backstage, emit SBOM+SLSA."""
    copier_exe = get_copier_bin(copier_bin)
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    val = validate_manifest_phase3(manifest, opa_bin=opa_bin)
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

    shutil.copy2(manifest_path, dest_dir / "factory-manifest.yaml")

    smoke = run_handover_smoke_phase3(dest_dir, spec["domain_profile"], inject_defect=inject_defect)
    gov_report = check_supplychain_and_governance(dest_dir, manifest, opa_bin=opa_bin)
    backstage_report = validate_backstage_descriptor(dest_dir / "catalog-info.yaml")

    prov_dir = dest_dir.parent / f"{dest_dir.name}-provisioning"
    prov_dir.mkdir(parents=True, exist_ok=True)
    sbom = generate_factory_sbom(dest_dir, meta["name"], spec["blueprint"]["version"], prov_dir / "sbom.cdx.json")
    tree_sha = sbom["metadata"]["component"]["hashes"][0]["content"]
    generate_slsa_provenance(
        factory_name=meta["name"],
        blueprint_name=spec["blueprint"]["name"],
        blueprint_version=spec["blueprint"]["version"],
        blueprint_digest=bp_digest,
        tree_sha256=tree_sha,
        out_path=prov_dir / "slsa-provenance.json",
    )

    passed = smoke["passed"] and gov_report["passed"] and backstage_report["passed"]
    record = {
        "schema": "metafactory/provisioning-record/v1",
        "phase": 3,
        "factory_name": f"factory-{meta['name']}",
        "domain_profile": spec["domain_profile"],
        "blueprint": {"name": spec["blueprint"]["name"], "version": spec["blueprint"]["version"], "digest": bp_digest},
        "dest_dir": str(dest_dir),
        "smoke_test": smoke,
        "policy_report": gov_report,
        "backstage_report": backstage_report,
        "sbom_path": str(prov_dir / "sbom.cdx.json"),
        "provenance_path": str(prov_dir / "slsa-provenance.json"),
        "tree_sha256": tree_sha,
        "passed": passed,
    }
    (prov_dir / "provisioning-record.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record
