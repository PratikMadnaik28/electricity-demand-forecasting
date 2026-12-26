"""Clean and validate EIA-930 hourly electricity demand data.

Reads the raw six-month CSV files in data/raw and writes one clean file:
data/processed/demand_hourly.parquet (one row per grid operator per hour).
"""
from datetime import datetime
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, Field, ValidationError

PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_DIR / "data" / "raw"
OUT_FILE = PROJECT_DIR / "data" / "processed" / "demand_hourly.parquet"

# Raw column name -> clean column name
COLUMNS = {
    "Balancing Authority": "balancing_authority",
    "Region": "region",
    "UTC Time at End of Hour": "utc_time",
    "Local Time at End of Hour": "local_time",
    "Demand (MW) (Adjusted)": "demand_mw",
    "Demand Forecast (MW)": "eia_forecast_mw",
}
TIME_FORMAT = "%m/%d/%Y %I:%M:%S %p"
OUTLIER_MULTIPLE = 5  # drop demand above 5x the operator's median


class DemandRecord(BaseModel):
    """The rules every clean row must follow."""

    balancing_authority: str = Field(min_length=2, max_length=6)
    region: str = Field(min_length=2)
    utc_time: datetime
    local_time: datetime
    demand_mw: float = Field(gt=0)
    eia_forecast_mw: float | None = None


def load_raw() -> pd.DataFrame:
    files = sorted(RAW_DIR.glob("EIA930_BALANCE_*.csv"))
    if not files:
        raise SystemExit(f"No CSV files found in {RAW_DIR}")
    frames = []
    for file in files:
        print(f"Reading {file.name}")
        frames.append(
            pd.read_csv(
                file,
                usecols=list(COLUMNS),
                thousands=",",
                encoding="utf-8-sig",
                # "NA" must stay text if it is ever used as a code
                keep_default_na=False,
                na_values=[""],
                low_memory=False,
            )
        )
    return pd.concat(frames, ignore_index=True).rename(columns=COLUMNS)


def clean(df: pd.DataFrame) -> pd.DataFrame:
    def report(label: str, before: int, after: int) -> None:
        print(f"  {label:<32}{before - after:>10,} rows removed")

    for col in ["utc_time", "local_time"]:
        df[col] = pd.to_datetime(df[col], format=TIME_FORMAT, errors="coerce")
    for col in ["demand_mw", "eia_forecast_mw"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    print("\nCleaning")
    n = len(df)
    df = df.dropna(subset=["balancing_authority", "region", "utc_time", "local_time"])
    report("Missing operator or time", n, len(df))

    n = len(df)
    df = df.dropna(subset=["demand_mw"])
    report("Missing demand", n, len(df))

    n = len(df)
    df = df[df["demand_mw"] > 0]
    report("Zero or negative demand", n, len(df))

    n = len(df)
    df = df.drop_duplicates(["balancing_authority", "utc_time"], keep="last")
    report("Duplicate hours", n, len(df))

    n = len(df)
    median = df.groupby("balancing_authority")["demand_mw"].transform("median")
    df = df[df["demand_mw"] <= OUTLIER_MULTIPLE * median]
    report(f"Outliers (over {OUTLIER_MULTIPLE}x median)", n, len(df))

    return df.sort_values(["balancing_authority", "utc_time"]).reset_index(drop=True)


def validate(df: pd.DataFrame) -> None:
    """Check every row with Pydantic and stop if any row breaks a rule."""
    print("\nValidating every row with Pydantic (this can take a minute)")
    names = list(df.columns)
    errors = 0
    for values in df.itertuples(index=False, name=None):
        row = dict(zip(names, values))
        if pd.isna(row["eia_forecast_mw"]):
            row["eia_forecast_mw"] = None
        try:
            DemandRecord(**row)
        except ValidationError as error:
            errors += 1
            if errors <= 3:
                print(error)
    if errors:
        raise SystemExit(f"{errors:,} rows failed validation. Nothing was saved.")
    print(f"  All {len(df):,} rows passed")


def main() -> None:
    raw = load_raw()
    print(f"\nRaw rows: {len(raw):,}")
    df = clean(raw)
    validate(df)

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT_FILE, index=False)

    print("\nSummary")
    print(f"  Clean rows:      {len(df):,}")
    print(f"  Grid operators:  {df['balancing_authority'].nunique()}")
    print(f"  Regions:         {df['region'].nunique()}")
    print(f"  First hour UTC:  {df['utc_time'].min()}")
    print(f"  Last hour UTC:   {df['utc_time'].max()}")
    print(f"  Saved to:        {OUT_FILE.relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
