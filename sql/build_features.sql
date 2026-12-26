-- Build the model inputs for a 24-hours-ahead forecast (BigQuery Standard SQL)
--
-- Every demand feature is at least 24 hours old, so the model never sees
-- information that would not exist when the forecast is made.
-- RANGE windows look back by real hours, not by rows, so a missing hour
-- gives NULL instead of silently using the wrong time.
CREATE OR REPLACE TABLE `electricity-forecast-518920.energy.demand_features`
PARTITION BY RANGE_BUCKET(year_month, GENERATE_ARRAY(202501, 202801, 1))
CLUSTER BY balancing_authority
AS
WITH base AS (
  SELECT
    balancing_authority,
    region,
    year_month,
    utc_time,
    -- The raw time marks the end of the hour, so step back to its start
    DATETIME_SUB(local_time, INTERVAL 1 HOUR) AS local_hour_start,
    DIV(UNIX_SECONDS(utc_time), 3600) AS hour_id,
    demand_mw,
    eia_forecast_mw
  FROM `electricity-forecast-518920.energy.demand_hourly`
  WHERE balancing_authority IN ('PJM', 'MISO', 'ERCO', 'SWPP', 'CISO', 'NYIS')
),
features AS (
  SELECT
    *,
    AVG(demand_mw) OVER (PARTITION BY balancing_authority ORDER BY hour_id RANGE BETWEEN 24 PRECEDING AND 24 PRECEDING) AS demand_lag_24h,
    AVG(demand_mw) OVER (PARTITION BY balancing_authority ORDER BY hour_id RANGE BETWEEN 48 PRECEDING AND 48 PRECEDING) AS demand_lag_48h,
    AVG(demand_mw) OVER (PARTITION BY balancing_authority ORDER BY hour_id RANGE BETWEEN 168 PRECEDING AND 168 PRECEDING) AS demand_lag_168h,
    AVG(demand_mw) OVER (PARTITION BY balancing_authority ORDER BY hour_id RANGE BETWEEN 47 PRECEDING AND 24 PRECEDING) AS avg_demand_prev_day,
    MAX(demand_mw) OVER (PARTITION BY balancing_authority ORDER BY hour_id RANGE BETWEEN 47 PRECEDING AND 24 PRECEDING) AS max_demand_prev_day,
    AVG(demand_mw) OVER (PARTITION BY balancing_authority ORDER BY hour_id RANGE BETWEEN 191 PRECEDING AND 24 PRECEDING) AS avg_demand_prev_week
  FROM base
)
SELECT
  balancing_authority,
  region,
  year_month,
  utc_time,
  local_hour_start,
  demand_mw,
  eia_forecast_mw,
  demand_lag_24h,
  demand_lag_48h,
  demand_lag_168h,
  avg_demand_prev_day,
  max_demand_prev_day,
  avg_demand_prev_week,
  EXTRACT(HOUR FROM local_hour_start) AS hour_of_day,
  EXTRACT(DAYOFWEEK FROM local_hour_start) AS day_of_week,
  EXTRACT(MONTH FROM local_hour_start) AS month,
  EXTRACT(DAYOFYEAR FROM local_hour_start) AS day_of_year,
  IF(EXTRACT(DAYOFWEEK FROM local_hour_start) IN (1, 7), 1, 0) AS is_weekend,
  -- US federal holidays
  IF(DATE(local_hour_start) IN (
    '2025-01-01', '2025-01-20', '2025-02-17', '2025-05-26', '2025-06-19', '2025-07-04',
    '2025-09-01', '2025-10-13', '2025-11-11', '2025-11-27', '2025-12-25',
    '2026-01-01', '2026-01-19', '2026-02-16', '2026-05-25', '2026-06-19', '2026-07-03',
    '2026-07-04', '2026-09-07', '2026-10-12', '2026-11-11', '2026-11-26', '2026-12-25'
  ), 1, 0) AS is_holiday
FROM features
WHERE demand_lag_24h IS NOT NULL
  AND demand_lag_168h IS NOT NULL;
