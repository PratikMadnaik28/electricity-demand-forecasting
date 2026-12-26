"""Turn the test-period predictions into one tidy CSV file for Tableau.

Each row is one operator, one hour and one series (actual demand or a
forecast). This shape lets Tableau color and filter by series directly.
"""
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent
IN_FILE = PROJECT_DIR / "data" / "processed" / "predictions.parquet"
OUT_FILE = PROJECT_DIR / "data" / "processed" / "tableau_forecasts.csv"

OPERATOR_NAMES = {
    "CISO": "California (CISO)",
    "ERCO": "Texas (ERCOT)",
    "MISO": "Midwest (MISO)",
    "NYIS": "New York (NYISO)",
    "PJM": "Mid-Atlantic (PJM)",
    "SWPP": "Central Plains (SPP)",
}
SERIES = {
    "demand_mw": "Actual demand",
    "xgboost_mw": "XGBoost",
    "demand_lag_24h": "Same hour yesterday",
    "eia_forecast_mw": "EIA forecast",
}


def main() -> None:
    if not IN_FILE.exists():
        raise SystemExit("Predictions not found. Run src/train_model.py first.")
    df = pd.read_parquet(IN_FILE)
    df["operator"] = df["balancing_authority"].map(OPERATOR_NAMES)
    df["actual_mw"] = df["demand_mw"]

    tidy = df.melt(
        id_vars=["operator", "local_hour_start", "actual_mw"],
        value_vars=list(SERIES),
        var_name="series",
        value_name="mw",
    ).dropna(subset=["mw"])
    tidy["abs_pct_error"] = (tidy["mw"] - tidy["actual_mw"]).abs() / tidy["actual_mw"]
    # Actual demand has no forecast error, so leave it blank instead of zero
    tidy.loc[tidy["series"] == "demand_mw", "abs_pct_error"] = None
    tidy["series"] = tidy["series"].map(SERIES)
    tidy = tidy.rename(columns={"local_hour_start": "local_time"})
    tidy = tidy.sort_values(["operator", "local_time", "series"])
    tidy = tidy.round({"mw": 1, "actual_mw": 1, "abs_pct_error": 5})
    tidy.to_csv(OUT_FILE, index=False, date_format="%Y-%m-%d %H:%M:%S")

    print(f"Saved {len(tidy):,} rows to {OUT_FILE.relative_to(PROJECT_DIR)}")
    print(f"File size: {OUT_FILE.stat().st_size / 1e6:.1f} MB")
    print("\nAverage error by series (%)")
    error = tidy.dropna(subset=["abs_pct_error"]).groupby("series")["abs_pct_error"].mean()
    print((100 * error).round(2).to_string())


if __name__ == "__main__":
    main()
