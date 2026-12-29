"""Train an XGBoost model that forecasts hourly demand 24 hours ahead.

Train:      January 2025 to April 2026
Validation: May to June 2026 (chooses the number of trees)
Test:       July 2026 onward (used once, only to measure the final error)
"""
import os
from pathlib import Path

import pandas as pd
import xgboost as xgb
from google.cloud import bigquery

PROJECT_ID = os.getenv("GCP_PROJECT_ID", "electricity-forecast-518920")
TABLE_ID = f"{PROJECT_ID}.energy.demand_features"

PROJECT_DIR = Path(__file__).resolve().parent.parent
PREDICTIONS_FILE = PROJECT_DIR / "data" / "processed" / "predictions.parquet"
RESULTS_DIR = PROJECT_DIR / "results"

VALIDATION_START = 202605
TEST_START = 202607

# Demand inputs are divided by the operator's average over the previous week,
# so one model can learn from both large and small operators.
SCALE = "avg_demand_prev_week"

# An EIA forecast far outside this range of last week's average is bad data
# (New York's drops almost to zero in November 2026), so treat it as missing.
EIA_VALID_RANGE = (0.4, 2.5)
DEMAND_INPUTS = [
    "demand_lag_24h",
    "demand_lag_48h",
    "demand_lag_168h",
    "avg_demand_prev_day",
    "max_demand_prev_day",
]
CALENDAR_INPUTS = [
    "hour_of_day",
    "day_of_week",
    "day_of_year",
    "is_weekend",
    "is_holiday",
    "holiday_yesterday",
    "holiday_last_week",
]
FEATURES = ["balancing_authority", *DEMAND_INPUTS, *CALENDAR_INPUTS]

PARAMS = {
    "objective": "reg:absoluteerror",
    "learning_rate": 0.05,
    "max_depth": 7,
    "min_child_weight": 10,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "tree_method": "hist",
    "enable_categorical": True,
    "random_state": 42,
}


def load_features() -> pd.DataFrame:
    print("Reading features from BigQuery")
    client = bigquery.Client(project=PROJECT_ID)
    rows = client.query(f"SELECT * FROM `{TABLE_ID}`").result()
    df = rows.to_arrow(create_bqstorage_client=False).to_pandas()
    return df.sort_values(["utc_time", "balancing_authority"]).reset_index(drop=True)


def remove_bad_eia_forecasts(df: pd.DataFrame) -> pd.DataFrame:
    ratio = df["eia_forecast_mw"] / df[SCALE]
    bad = ratio.notna() & ~ratio.between(*EIA_VALID_RANGE)
    in_test = bad & (df["year_month"] >= TEST_START)
    print(f"Bad EIA forecasts ignored: {bad.sum():,} hours, {in_test.sum():,} in the test period")
    if in_test.any():
        print(df.loc[in_test, "balancing_authority"].value_counts().to_string(header=False))
    df["eia_forecast_mw"] = df["eia_forecast_mw"].mask(bad)
    return df


def make_inputs(df: pd.DataFrame) -> pd.DataFrame:
    x = df[DEMAND_INPUTS].div(df[SCALE], axis=0)

    # A holiday also distorts "same hour yesterday" and "same hour last week"
    date = df["local_hour_start"].dt.normalize()
    holidays = set(date[df["is_holiday"] == 1])
    x["holiday_yesterday"] = (date - pd.Timedelta(days=1)).isin(holidays).astype(int)
    x["holiday_last_week"] = (date - pd.Timedelta(days=7)).isin(holidays).astype(int)

    for col in ["hour_of_day", "day_of_week", "day_of_year", "is_weekend", "is_holiday"]:
        x[col] = df[col].astype(int)
    operators = sorted(df["balancing_authority"].unique())
    x["balancing_authority"] = pd.Categorical(df["balancing_authority"], operators)
    return x[FEATURES]


def train(df: pd.DataFrame, x: pd.DataFrame) -> xgb.XGBRegressor:
    y = df["demand_mw"] / df[SCALE]
    is_train = df["year_month"] < VALIDATION_START
    is_valid = df["year_month"].between(VALIDATION_START, TEST_START - 1)
    print(f"Training on {is_train.sum():,} rows, validating on {is_valid.sum():,}")

    search = xgb.XGBRegressor(n_estimators=3000, early_stopping_rounds=100, **PARAMS)
    search.fit(x[is_train], y[is_train], eval_set=[(x[is_valid], y[is_valid])], verbose=False)
    trees = search.best_iteration + 1
    print(f"Best number of trees: {trees}")

    # Retrain with the validation months included, still without the test months
    before_test = df["year_month"] < TEST_START
    model = xgb.XGBRegressor(n_estimators=trees, **PARAMS)
    model.fit(x[before_test], y[before_test])
    return model


def mape(actual: pd.Series, forecast: pd.Series) -> float:
    return float(100 * ((actual - forecast).abs() / actual).mean())


def evaluate(test: pd.DataFrame) -> pd.DataFrame:
    groups = [("ALL SIX", test), *test.groupby("balancing_authority")]
    rows = []
    for name, g in groups:
        both = g[g["eia_forecast_mw"].notna()]
        rows.append(
            {
                "grid_operator": name,
                "test_hours": len(g),
                "last_week": mape(g["demand_mw"], g["demand_lag_168h"]),
                "yesterday": mape(g["demand_mw"], g["demand_lag_24h"]),
                "xgboost": mape(g["demand_mw"], g["xgboost_mw"]),
                # Compared only on hours that have an EIA forecast
                "eia_hours": len(both),
                "xgboost_eia_hours": mape(both["demand_mw"], both["xgboost_mw"]),
                "eia_forecast": mape(both["demand_mw"], both["eia_forecast_mw"]),
            }
        )
    return pd.DataFrame(rows).round(2)


def main() -> None:
    df = remove_bad_eia_forecasts(load_features())
    x = make_inputs(df)
    model = train(df, x)

    df["xgboost_mw"] = model.predict(x).astype(float) * df[SCALE]
    test = df[df["year_month"] >= TEST_START].copy()
    results = evaluate(test)

    PREDICTIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(exist_ok=True)
    keep = [
        "balancing_authority", "region", "utc_time", "local_hour_start", "demand_mw",
        "demand_lag_24h", "demand_lag_168h", "eia_forecast_mw", "xgboost_mw",
    ]
    test[keep].to_parquet(PREDICTIONS_FILE, index=False)
    results.to_csv(RESULTS_DIR / "model_results.csv", index=False)

    importance = pd.Series(model.feature_importances_, index=FEATURES)
    importance = importance.sort_values(ascending=False).round(3)
    importance.rename("importance").to_csv(
        RESULTS_DIR / "feature_importance.csv", index_label="feature"
    )

    print("\nAverage error on the test period (MAPE %, lower is better)")
    print(results.to_string(index=False))
    total = results.iloc[0]
    for baseline in ["last_week", "yesterday"]:
        change = 100 * (1 - total["xgboost"] / total[baseline])
        print(f"XGBoost error vs {baseline}: {change:.1f}% lower")
    print("\nMost important inputs")
    print(importance.head(5).to_string())


if __name__ == "__main__":
    main()
