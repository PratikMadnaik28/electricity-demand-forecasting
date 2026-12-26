-- Error (MAPE %) of three simple forecasts on the test period, July 2026 onward
SELECT
  COALESCE(balancing_authority, 'ALL SIX') AS grid_operator,
  COUNT(*) AS test_hours,
  COUNT(eia_forecast_mw) AS hours_with_eia,
  ROUND(100 * AVG(ABS(demand_mw - demand_lag_168h) / demand_mw), 2) AS last_week_error_pct,
  ROUND(100 * AVG(ABS(demand_mw - demand_lag_24h) / demand_mw), 2) AS yesterday_error_pct,
  ROUND(100 * AVG(ABS(demand_mw - eia_forecast_mw) / demand_mw), 2) AS eia_error_pct
FROM `electricity-forecast-518920.energy.demand_features`
WHERE year_month >= 202607
GROUP BY ROLLUP(balancing_authority)
ORDER BY grid_operator;
