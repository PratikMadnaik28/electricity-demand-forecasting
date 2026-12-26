-- Explore hourly electricity demand (BigQuery Standard SQL)

-- 1. How large and how complete is each grid operator?
--    pct_complete compares each operator with the most complete one.
SELECT
  balancing_authority,
  ANY_VALUE(region) AS region,
  COUNT(*) AS hours,
  ROUND(100 * COUNT(*) / MAX(COUNT(*)) OVER (), 1) AS pct_complete,
  ROUND(AVG(demand_mw)) AS avg_demand_mw,
  ROUND(MAX(demand_mw)) AS peak_demand_mw,
  COUNT(eia_forecast_mw) AS hours_with_forecast
FROM `electricity-forecast-518920.energy.demand_hourly`
GROUP BY balancing_authority
ORDER BY avg_demand_mw DESC;

-- 2. At what local hour does demand peak for six large operators?
--    The hour marks the end of the period: 18 means 5 PM to 6 PM.
WITH hourly AS (
  SELECT
    balancing_authority,
    EXTRACT(HOUR FROM local_time) AS hour_of_day,
    AVG(demand_mw) AS avg_mw
  FROM `electricity-forecast-518920.energy.demand_hourly`
  WHERE balancing_authority IN ('PJM', 'MISO', 'ERCO', 'SWPP', 'CISO', 'NYIS')
  GROUP BY balancing_authority, hour_of_day
)
SELECT
  balancing_authority,
  hour_of_day AS peak_hour,
  ROUND(avg_mw) AS peak_hour_mw,
  ROUND(100 * (avg_mw / AVG(avg_mw) OVER (PARTITION BY balancing_authority) - 1), 1) AS pct_above_average
FROM hourly
WHERE TRUE
QUALIFY RANK() OVER (PARTITION BY balancing_authority ORDER BY avg_mw DESC) = 1
ORDER BY peak_hour_mw DESC;
