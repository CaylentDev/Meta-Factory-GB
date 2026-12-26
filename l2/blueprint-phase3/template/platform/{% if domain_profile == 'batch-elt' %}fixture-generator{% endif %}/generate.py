"""Blueprint synthetic fixture generator (Section 4.5 fixture bootstrap). Never reads prod."""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

import yaml


def generate_fixtures(factory_root: Path) -> dict:
    cfg_path = factory_root / "platform" / "fixture-generator" / "config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    rng = random.Random(int(cfg["seed"]))
    claim_date = cfg["claim_date"]
    n_rows = int(cfg["row_count"])

    fixtures_dir = factory_root / "fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)

    # 1. Synthetic provider_ref.csv
    providers = [
        {"provider_id": f"PRV-{i:04d}", "provider_name": f"Clinic {i}", "specialty": rng.choice(["primary", "cardiology", "orthopedics", "imaging"]), "state": rng.choice(["TX", "CA", "NY", "IL"])}
        for i in range(1, 21)
    ]
    prov_path = fixtures_dir / "provider_ref.csv"
    with prov_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["provider_id", "provider_name", "specialty", "state"])
        w.writeheader()
        w.writerows(providers)

    # 2. Synthetic claims_extract.csv (includes member_id, null denial_codes, and free-text PII in denial_reason)
    denial_reasons = [
        "Prior auth missing; contact john.doe@example.com or 555-123-4567",
        "Duplicate submission for SSN 123-45-6789 on file",
        "Out of network provider",
        "Missing diagnosis code; member MEM-998877 called",
    ]
    claims = []
    for i in range(1, n_rows + 1):
        has_denial = (i % 4 == 0)
        denial_code = f"D{rng.choice([10, 20, 30])}" if has_denial else ""
        denial_reason = rng.choice(denial_reasons) if has_denial else ""
        claims.append({
            "claim_id": f"CLM-{claim_date.replace('-', '')}-{i:05d}",
            "member_id": f"MEM-{100000 + i}",
            "provider_id": rng.choice(providers)["provider_id"],
            "claim_date": claim_date,
            "amount_usd": f"{rng.uniform(50.0, 2500.0):.2f}",
            "denial_code": denial_code,
            "denial_reason": denial_reason,
        })
    claims_path = fixtures_dir / "claims_extract.csv"
    with claims_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["claim_id", "member_id", "provider_id", "claim_date", "amount_usd", "denial_code", "denial_reason"],
        )
        w.writeheader()
        w.writerows(claims)

    manifest = {
        "source": "blueprint-synthetic-generator",
        "seed": cfg["seed"],
        "claim_date": claim_date,
        "claims_rows": len(claims),
        "provider_rows": len(providers),
    }
    (fixtures_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    print(json.dumps(generate_fixtures(root)))
