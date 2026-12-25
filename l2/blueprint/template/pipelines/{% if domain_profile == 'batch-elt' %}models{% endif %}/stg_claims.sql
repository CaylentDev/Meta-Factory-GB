CREATE OR REPLACE TABLE stg_claims AS
SELECT
  CAST(claim_id AS VARCHAR) AS claim_id,
  CAST(provider_id AS VARCHAR) AS provider_id,
  CAST(claim_date AS VARCHAR) AS claim_date,
  CAST(amount_usd AS DOUBLE) AS amount_usd,
  NULLIF(CAST(denial_code AS VARCHAR), '') AS denial_code,
  NULLIF(CAST(denial_reason AS VARCHAR), '') AS denial_reason
FROM read_csv_auto('__FIXTURES_DIR__/claims_extract.csv', header=true)
WHERE CAST(claim_date AS VARCHAR) = '__CLAIM_DATE__';
