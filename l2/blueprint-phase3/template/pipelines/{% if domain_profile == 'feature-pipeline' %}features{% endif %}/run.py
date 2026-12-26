"""Deterministic offline + online feature pipeline (DuckDB stand-in)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

REFERENCE_NOW_ISO = "2027-01-12T12:00:00Z"


def run_feature_pipeline(
    factory_root: Path,
    db_path: Path,
    lineage_dir: Path,
    log_path: Path,
    inject_defect: str | None = None,
) -> dict[str, Any]:
    history = json.loads((factory_root / "fixtures" / "feature_history.json").read_text(encoding="utf-8"))
    labels = json.loads((factory_root / "fixtures" / "entity_labels.json").read_text(encoding="utf-8"))

    con = duckdb.connect(str(db_path))
    con.execute("DROP TABLE IF EXISTS feature_history")
    con.execute("DROP TABLE IF EXISTS entity_labels")
    con.execute("DROP TABLE IF EXISTS offline_training_features")
    con.execute("DROP TABLE IF EXISTS online_feature_snapshot")

    con.execute("CREATE TABLE feature_history (customer_id VARCHAR, feature_ts TIMESTAMP, tx_count_30d INTEGER, avg_spend_30d DOUBLE)")
    for r in history:
        con.execute("INSERT INTO feature_history VALUES (?, ?, ?, ?)", [r["customer_id"], r["feature_ts"], r["tx_count_30d"], r["avg_spend_30d"]])

    con.execute("CREATE TABLE entity_labels (customer_id VARCHAR, label_ts TIMESTAMP, churn_label INTEGER)")
    for r in labels:
        con.execute("INSERT INTO entity_labels VALUES (?, ?, ?)", [r["customer_id"], r["label_ts"], r["churn_label"]])

    if inject_defect == "future_leak_pit_join":
        # Deliberate defect: joins latest feature ignoring feature_ts <= label_ts (future leakage!)
        con.execute("""
            CREATE TABLE offline_training_features AS
            SELECT l.customer_id, l.label_ts, l.churn_label, f.feature_ts, f.tx_count_30d, f.avg_spend_30d
            FROM entity_labels l
            JOIN (
                SELECT customer_id, feature_ts, tx_count_30d, avg_spend_30d,
                       ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY feature_ts DESC) AS rn
                FROM feature_history
            ) f ON l.customer_id = f.customer_id AND f.rn = 1
        """)
    else:
        # Correct point-in-time join: latest feature_ts <= label_ts
        con.execute("""
            CREATE TABLE offline_training_features AS
            SELECT customer_id, label_ts, churn_label, feature_ts, tx_count_30d, avg_spend_30d
            FROM (
                SELECT l.customer_id, l.label_ts, l.churn_label, f.feature_ts, f.tx_count_30d, f.avg_spend_30d,
                       ROW_NUMBER() OVER (PARTITION BY l.customer_id, l.label_ts ORDER BY f.feature_ts DESC) AS rn
                FROM entity_labels l
                JOIN feature_history f
                  ON l.customer_id = f.customer_id
                 AND f.feature_ts <= l.label_ts
            ) ranked
            WHERE rn = 1
        """)

    # Online feature snapshot = latest feature value per customer_id
    con.execute("""
        CREATE TABLE online_feature_snapshot AS
        SELECT customer_id, feature_ts, tx_count_30d, avg_spend_30d
        FROM (
            SELECT customer_id, feature_ts, tx_count_30d, avg_spend_30d,
                   ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY feature_ts DESC) AS rn
            FROM feature_history
        ) t
        WHERE rn = 1
    """)

    offline_cnt = con.execute("SELECT COUNT(*) FROM offline_training_features").fetchone()[0]
    online_cnt = con.execute("SELECT COUNT(*) FROM online_feature_snapshot").fetchone()[0]
    con.close()

    lineage_dir.mkdir(parents=True, exist_ok=True)
    (lineage_dir / "openlineage-features.json").write_text(json.dumps({
        "eventType": "COMPLETE",
        "job": {"namespace": "metafactory.features", "name": "customer_features_pit"},
        "inputs": [{"name": "feature_history"}, {"name": "entity_labels"}],
        "outputs": [{"name": "offline_training_features"}, {"name": "online_feature_snapshot"}],
    }, indent=2) + "\n", encoding="utf-8")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(f"feature_run offline_rows={offline_cnt} online_rows={online_cnt}\n", encoding="utf-8")

    return {
        "offline_rows": offline_cnt,
        "online_rows": online_cnt,
        "reference_now_iso": REFERENCE_NOW_ISO,
        "db_path": str(db_path),
    }
