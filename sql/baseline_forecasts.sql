-- Error (MAPE %) of three simple forecasts on the test period, July 2026 onward
-- EIA forecasts far outside last week's average demand are bad data, so they
-- are treated as missing (same rule as src/train_model.py).
WITH test AS (
  SELECT
    * EXCEPT (eia_forecast_mw),
    IF(eia_forecast_mw / avg_demand_prev_week BETWEEN 0.4 AND 2.5, eia_forecast_mw, NULL) AS eia_forecast_mw
  FROM `electricity-forecast-518920.energy.demand_features`
  WHERE year_month >= 202607
)
SELECT
  COALESCE(balancing_authority, 'ALL SIX') AS grid_operator,
  COUNT(*) AS test_hours,
  COUNT(eia_forecast_mw) AS hours_with_eia,
  ROUND(100 * AVG(ABS(demand_mw - demand_lag_168h) / demand_mw), 2) AS last_week_error_pct,
  ROUND(100 * AVG(ABS(demand_mw - demand_lag_24h) / demand_mw), 2) AS yesterday_error_pct,
  ROUND(100 * AVG(ABS(demand_mw - eia_forecast_mw) / demand_mw), 2) AS eia_error_pct
FROM test
GROUP BY ROLLUP(balancing_authority)
ORDER BY grid_operator;
