"""Gate G3: Lock integrity, pipeline run on synthetic fixtures, locked data-contract/DQ/PII evals."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import duckdb
import yaml

from hooks.lock_guard import verify_lock
from lib.frontmatter import parse_spec_md


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_data_contract_check(con: duckdb.DuckDBPyConnection, contract_path: Path) -> list[str]:
    contract = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    table = contract["dataset"]
    errors: list[str] = []
    cols = con.execute(f"DESCRIBE {table}").fetchall()
    col_map = {c[0]: c[1].upper() for c in cols}
    for field in contract["fields"]:
        fname = field["name"]
        if fname not in col_map:
            errors.append(f"CONTRACT-001: missing column '{fname}' in {table}")
            continue
        if not field.get("nullable", True):
            nulls = con.execute(f"SELECT COUNT(*) FROM {table} WHERE {fname} IS NULL").fetchone()[0]
            if nulls > 0:
                errors.append(f"CONTRACT-002: non-nullable column '{fname}' has {nulls} NULLs")
    return errors


def run_g3(factory_root: Path, spec_path: Path, claim_date: str = "2027-01-12") -> dict[str, Any]:
    violations: list[str] = []
    eval_results: dict[str, Any] = {}

    # 1. Fail-closed lock integrity check
    lock_res = verify_lock(factory_root)
    if not lock_res["passed"]:
        return {"gate": "G3", "passed": False, "violations": lock_res["violations"], "eval_results": {}}

    fm, _ = parse_spec_md(spec_path)
    sc = fm["spec_contract"]

    # 2. Run pipeline on synthetic fixtures into temp DuckDB
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "g3_test.duckdb"
        log_path = Path(tmp) / "pipeline.log"
        runner = _load_module(factory_root / "pipelines" / "run.py", "pipeline_run_g3")
        run_info = runner.run_pipeline(
            factory_root=factory_root,
            db_path=db_path,
            claim_date=claim_date,
            log_path=log_path,
        )

        con = duckdb.connect(str(db_path), read_only=True)
        try:
            # 3. Data contract check
            for rel_contract in sc["contracts"]:
                c_errs = run_data_contract_check(con, factory_root / rel_contract)
                violations.extend(c_errs)

            # 4. Run every locked eval declared in spec.yaml
            log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
            for ev in sc["evals"]:
                eid = ev["id"]
                ev_file = factory_root / ev["path"] / f"{eid}.py"
                if not ev_file.exists():
                    violations.append(f"G3-MISSING-EVAL: {ev_file}")
                    continue
                mod = _load_module(ev_file, f"eval_{eid}")
                res = mod.evaluate(con=con, factory_root=factory_root, log_text=log_text)
                eval_results[eid] = res
                if not res.get("passed"):
                    violations.append(f"G3-EVAL-FAIL[{eid}]: {res.get('detail', 'failed')}")
        finally:
            con.close()

    return {
        "gate": "G3",
        "passed": len(violations) == 0,
        "violations": violations,
        "eval_results": eval_results,
        "rows_written": run_info.get("rows_written", 0),
    }
