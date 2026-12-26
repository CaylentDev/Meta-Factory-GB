"""Local Python/DuckDB asset runner (stand-in for dbt + Dagster + Iceberg + OpenLineage)."""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

# Ensure pipelines/ is importable when loaded via importlib
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from redact import redact_log_line, redact_text  # noqa: E402


def _emit_openlineage(
    lineage_dir: Path,
    event_type: str,
    run_id: str,
    run_env: str,
    commit_sha: str,
    rows_written: int | None = None,
) -> None:
    lineage_dir.mkdir(parents=True, exist_ok=True)
    event = {
        "eventType": event_type,
        "eventTime": datetime.now(timezone.utc).isoformat(),
        "run": {
            "runId": run_id,
            "facets": {
                "metaFactory": {
                    "environment": run_env,
                    "commitSha": commit_sha,
                    "rowsWritten": rows_written,
                }
            },
        },
        "job": {
            "namespace": "factory-claims-analytics",
            "name": "claims_enrichment",
        },
        "inputs": [
            {"namespace": "synthetic-fixtures", "name": "claims_extract"},
            {"namespace": "synthetic-fixtures", "name": "provider_ref"},
        ],
        "outputs": [
            {"namespace": f"{run_env}-duckdb", "name": "claims_enriched"},
        ],
        "producer": "https://breakthruventures.ai/meta-factory/phase0-runner",
        "schemaURL": "https://openlineage.io/spec/2-0-2/OpenLineage.json",
    }
    out_file = lineage_dir / f"{event_type.lower()}_{run_id}.json"
    out_file.write_text(json.dumps(event, indent=2) + "\n", encoding="utf-8")


def run_pipeline(
    factory_root: Path,
    db_path: Path,
    claim_date: str = "2027-01-12",
    lineage_dir: Path | None = None,
    log_path: Path | None = None,
    run_env: str = "test",
    commit_sha: str = "local",
) -> dict[str, Any]:
    run_id = str(uuid.uuid4())
    logs: list[str] = []

    def log(msg: str) -> None:
        logs.append(redact_log_line(msg))

    if lineage_dir is not None:
        _emit_openlineage(lineage_dir, "START", run_id, run_env, commit_sha)

    fixtures_dir = factory_root / "fixtures"
    models_dir = factory_root / "pipelines" / "models"

    con = duckdb.connect(str(db_path))
    try:
        for model_name in ("stg_providers.sql", "stg_claims.sql"):
            sql = (models_dir / model_name).read_text(encoding="utf-8")
            sql = sql.replace("__FIXTURES_DIR__", str(fixtures_dir)).replace("__CLAIM_DATE__", claim_date)
            con.execute(sql)
            log(f"[{run_env}] executed {model_name}")

        # Apply FC-1 PII redaction in Python before final model
        rows = con.execute(
            "SELECT claim_id, provider_id, claim_date, amount_usd, denial_code, denial_reason FROM stg_claims"
        ).fetchall()
        con.execute(
            "CREATE OR REPLACE TABLE stg_claims_redacted (claim_id VARCHAR, provider_id VARCHAR, claim_date VARCHAR, amount_usd DOUBLE, denial_code VARCHAR, denial_reason_redacted VARCHAR)"
        )
        redacted_rows = [
            (cid, pid, cdate, amt, dcode, redact_text(dreason))
            for (cid, pid, cdate, amt, dcode, dreason) in rows
        ]
        con.executemany("INSERT INTO stg_claims_redacted VALUES (?, ?, ?, ?, ?, ?)", redacted_rows)
        log(f"[{run_env}] redacted {len(redacted_rows)} staged claim rows (no raw payloads logged)")

        final_sql = (models_dir / "claims_enriched.sql").read_text(encoding="utf-8")
        final_sql = final_sql.replace("__CLAIM_DATE__", claim_date)
        con.execute(final_sql)
        rows_written = con.execute(
            "SELECT COUNT(*) FROM claims_enriched WHERE claim_date = ?", [claim_date]
        ).fetchone()[0]
        log(f"[{run_env}] wrote {rows_written} rows to claims_enriched partition claim_date={claim_date}")
    finally:
        con.close()

    if lineage_dir is not None:
        _emit_openlineage(lineage_dir, "COMPLETE", run_id, run_env, commit_sha, rows_written=rows_written)

    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("\n".join(logs) + "\n", encoding="utf-8")

    return {"run_id": run_id, "claim_date": claim_date, "rows_written": rows_written}
