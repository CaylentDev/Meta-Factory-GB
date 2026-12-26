CREATE OR REPLACE TABLE stg_providers AS
SELECT
  CAST(provider_id AS VARCHAR) AS provider_id,
  CAST(provider_name AS VARCHAR) AS provider_name,
  CAST(specialty AS VARCHAR) AS specialty,
  CAST(state AS VARCHAR) AS state
FROM read_csv_auto('__FIXTURES_DIR__/provider_ref.csv', header=true);
