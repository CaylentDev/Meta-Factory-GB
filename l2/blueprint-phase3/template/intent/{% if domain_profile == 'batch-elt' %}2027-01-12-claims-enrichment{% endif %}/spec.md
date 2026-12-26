---
spec_contract:
  schema: metafactory/spec-contract/v1
  risk_tier: standard
  allowed_paths: [pipelines/, orchestration/]
  locked_paths: [contracts/, evals/]
  datasets:
    inputs:
      - { name: claims_extract, classification: confidential }
      - { name: provider_ref, classification: internal }
    outputs:
      - { name: claims_enriched, format: iceberg, partition_by: [claim_date], classification: confidential }
  contracts:
    - contracts/claims_enriched.contract.yaml
  evals:
    - { id: dq_claim_id_unique, path: evals/dq/, threshold: "failures == 0" }
    - { id: dq_provider_referential, path: evals/dq/, threshold: "failures == 0" }
    - { id: dq_rowcount_band, path: evals/dq/, threshold: "within 20% of baseline" }
    - { id: pii_no_member_ids_in_output, path: evals/pii/, threshold: "matches == 0" }
    - { id: pii_no_unredacted_denial_text, path: evals/pii/, threshold: "matches == 0" }
  slos:
    freshness: "06:00 local"
    staging_acceptance: [contract_valid, all_evals_pass, lineage_emitted]
  flagged_concerns:
    - { id: FC-1, owner: privacy-officer, resolution: "redact free-text denial reason" }
---
# Spec: Daily claims enrichment pipeline (from intent.md 2027-01-12)

## Sources
- `claims_extract` (synthetic fixture, confidential)
- `provider_ref` (synthetic fixture, internal)

## Outputs
- `claims_enriched` (Iceberg / DuckDB stand-in, partitioned by `claim_date`, confidential)

## Data contract
- `contracts/claims_enriched.contract.yaml`

## Transformations
- Stage claims and providers, LEFT JOIN providers on `provider_id`, preserve rows with NULL/empty `denial_code`, drop `member_id`, redact free-text `denial_reason`.

## Quality rules
- `claim_id` unique, `provider_id` referential integrity, row-count within 20% of seasonality-adjusted baseline, zero member IDs and zero unredacted PII in output or logs.

## Acceptance criteria
- `dq_claim_id_unique`: zero duplicate `claim_id` rows.
- `dq_provider_referential`: every `provider_id` exists in `provider_ref`.
- `dq_rowcount_band`: row count within 20% of baseline (100 rows on synthetic fixture).
- `pii_no_member_ids_in_output`: no `member_id` column and no `MEM-\d+` strings in output or logs.
- `pii_no_unredacted_denial_text`: no emails, phone numbers, or SSNs in output or logs.

## Scope
- Allowed paths: `pipelines/`, `orchestration/`. Out of scope: `contracts/`, `evals/`, protected paths.

## Flagged concerns
- FC-1 (`privacy-officer`): redact free-text denial reason.

## Approval
- Recorded externally in `approvals.json` bound to commit SHA.
