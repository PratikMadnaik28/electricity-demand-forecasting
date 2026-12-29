# US Electricity Demand Forecasting

Forecasts hourly electricity demand 24 hours ahead for six large US grid operators, using BigQuery, XGBoost and Tableau.

**Result:** the XGBoost model's average error (MAPE) is **3.62%**, which is **17% lower** than assuming demand will match the same hour yesterday (4.37%). It was tested on almost six months of unseen data, July to December 2026.

**[View the live Tableau dashboard](https://public.tableau.com/app/profile/pratik.madnaik/viz/USElectricityDemandForecast/ForecastDashboard)**

![Forecast dashboard](images/dashboard.png)

## Results

Average error (MAPE) on the test period. Lower is better.

| Grid operator | Same hour last week | Same hour yesterday | XGBoost | EIA forecast* |
|---|---|---|---|---|
| **All six** | 7.50% | 4.37% | **3.62%** | 4.25% |
| California (CISO) | 8.92% | 4.78% | 3.86% | 8.54% |
| Texas (ERCOT) | 6.16% | 3.25% | 3.10% | 1.34% |
| Midwest (MISO) | 6.29% | 3.93% | 2.79% | 2.34% |
| New York (NYISO) | 8.97% | 6.01% | 5.14% | 2.48% |
| Mid-Atlantic (PJM) | 7.68% | 4.48% | 3.66% | 3.52% |
| Central Plains (SPP) | 6.96% | 3.74% | 3.18% | 7.64% |

\* The day-ahead forecast that grid operators report to EIA, scored only on the hours where it is available.

**What the results show**

- XGBoost beats both simple baselines for all six operators.
- The operators' own forecasts are more accurate in four of the six regions. This model uses no weather data, which is a likely reason.
- The reported forecasts for California and Central Plains have unusually large errors. They may not measure demand in the same way as the actual values, so they are not evidence that this model is better there.
- In New York, some of the largest misses are on summer peak days.

## How it works

```
EIA CSV files -> Pandas + Pydantic -> BigQuery -> SQL features -> XGBoost -> Tableau
```

1. **Clean and validate** (`src/clean_data.py`): combines 1,048,945 raw hourly rows, removes bad values and checks all 916,763 remaining rows with Pydantic.
2. **Load** (`src/load_to_bigquery.py`): loads a table partitioned by month and clustered by operator. A one-month query scans 93% less data than a full-table query.
3. **Build features** (`sql/build_features.sql`): uses window functions for demand 24, 48 and 168 hours earlier, plus recent averages and calendar fields.
4. **Train and test** (`src/train_model.py`): trains one model for all six operators and compares it with the baselines.
5. **Export** (`src/export_for_tableau.py`): creates the file behind the dashboard.

## Key decisions

- **No data leakage:** every demand feature is at least 24 hours old.
- **Split by time:** trained on January 2025 to April 2026, tuned the number of trees on May and June 2026, and tested on July 2026 onward.
- **Gap-safe windows:** features look back by actual hours, not rows, so a missing hour cannot shift the values.
- **One scale for all operators:** demand is divided by each operator's average over the previous week.

## Data quality findings

- About 13% of raw rows had no demand value. 97% of those came from nine operators that never report demand.
- New York's reported forecast dropped almost to zero for 46 hours in the test period. These values are treated as missing, which changed its error from 3.54% to 2.48%.

## Run it yourself

You need Python 3, the Google Cloud CLI and a BigQuery project. The free BigQuery sandbox is enough.

```bash
git clone https://github.com/PratikMadnaik28/electricity-demand-forecasting.git
cd electricity-demand-forecasting
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Download the raw data
mkdir -p data/raw
for f in 2025_Jan_Jun 2025_Jul_Dec 2026_Jan_Jun 2026_Jul_Dec; do
  curl -fL -o data/raw/EIA930_BALANCE_$f.csv \
    https://www.eia.gov/electricity/gridmonitor/sixMonthFiles/EIA930_BALANCE_$f.csv
done

# Use your own project
gcloud auth application-default login
export GCP_PROJECT_ID=your-project-id

python src/clean_data.py
python src/load_to_bigquery.py
# Run sql/build_features.sql in BigQuery, with your project ID in the table names
python src/train_model.py
python src/export_for_tableau.py
```

EIA updates its files, so your results may differ slightly.

## Next steps

- Add temperature forecasts, especially for summer peaks.
- Investigate the reported forecasts for California and Central Plains.
- Schedule a daily refresh with GitHub Actions.

## Data source

[EIA Hourly Electric Grid Monitor](https://www.eia.gov/electricity/gridmonitor/) (Form EIA-930), US Energy Information Administration.
