-- Idempotent partition overwrite by claim_date; preserves rows with NULL denial_code
CREATE TABLE IF NOT EXISTS claims_enriched (
  claim_id VARCHAR,
  claim_date VARCHAR,
  provider_id VARCHAR,
  provider_name VARCHAR,
  specialty VARCHAR,
  state VARCHAR,
  amount_usd DOUBLE,
  denial_code VARCHAR,
  denial_reason_redacted VARCHAR
);
DELETE FROM claims_enriched WHERE claim_date = '__CLAIM_DATE__';
INSERT INTO claims_enriched
SELECT
  c.claim_id,
  c.claim_date,
  c.provider_id,
  p.provider_name,
  p.specialty,
  p.state,
  c.amount_usd,
  c.denial_code,
  c.denial_reason_redacted
FROM stg_claims_redacted c
LEFT JOIN stg_providers p ON c.provider_id = p.provider_id;
