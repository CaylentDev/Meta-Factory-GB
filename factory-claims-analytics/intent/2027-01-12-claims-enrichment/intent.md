# Intent: Daily claims enrichment pipeline (2027-01-12)

## Problem
Analytics needs daily claims enriched with provider attributes and denial codes, delivered by 06:00 local, with zero raw member identifiers or unredacted PII in outputs.

## Proposed outcome
A staging-deployed `batch-elt` pipeline producing `claims_enriched` partitioned by `claim_date`.

## Affected users and systems
- Claims analytics team
- `factory-claims-analytics`

## Constraints
- Data classification ceiling: `confidential`; synthetic staging fixtures only.
- Free-text denial reasons must be redacted (privacy-officer FC-1).

## Open questions
- None after FC-1 resolution.
