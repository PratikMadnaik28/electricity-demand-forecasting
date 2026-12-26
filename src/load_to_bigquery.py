"""Load the clean demand data into a partitioned, clustered BigQuery table.

Input:  data/processed/demand_hourly.parquet
Output: energy.demand_hourly in BigQuery

The table is partitioned by month number (for example 202607) instead of by
date, because the free BigQuery sandbox expires date partitions older than
60 days. It is clustered by grid operator.
"""
import os
from pathlib import Path

import pandas as pd
from google.cloud import bigquery

PROJECT_ID = os.getenv("GCP_PROJECT_ID", "electricity-forecast-518920")
DATASET_ID = f"{PROJECT_ID}.energy"
TABLE_ID = f"{DATASET_ID}.demand_hourly"
LOCATION = "US"

PROJECT_DIR = Path(__file__).resolve().parent.parent
IN_FILE = PROJECT_DIR / "data" / "processed" / "demand_hourly.parquet"

SCHEMA = [
    bigquery.SchemaField("balancing_authority", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("region", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("utc_time", "TIMESTAMP", mode="REQUIRED"),
    bigquery.SchemaField("local_time", "DATETIME", mode="REQUIRED"),
    bigquery.SchemaField("demand_mw", "FLOAT64", mode="REQUIRED"),
    bigquery.SchemaField("eia_forecast_mw", "FLOAT64"),
    bigquery.SchemaField("year_month", "INT64", mode="REQUIRED"),
]


def read_clean_data() -> pd.DataFrame:
    if not IN_FILE.exists():
        raise SystemExit("Clean data not found. Run src/clean_data.py first.")
    df = pd.read_parquet(IN_FILE)
    df["utc_time"] = df["utc_time"].dt.tz_localize("UTC")
    df["year_month"] = df["utc_time"].dt.year * 100 + df["utc_time"].dt.month
    df["year_month"] = df["year_month"].astype("int64")
    return df[[field.name for field in SCHEMA]]


def load(client: bigquery.Client, df: pd.DataFrame) -> bigquery.Table:
    dataset = bigquery.Dataset(DATASET_ID)
    dataset.location = LOCATION
    client.create_dataset(dataset, exists_ok=True)

    config = bigquery.LoadJobConfig(
        schema=SCHEMA,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        range_partitioning=bigquery.RangePartitioning(
            field="year_month",
            range_=bigquery.PartitionRange(start=202501, end=202801, interval=1),
        ),
        clustering_fields=["balancing_authority"],
    )
    print(f"Loading {len(df):,} rows into {TABLE_ID}")
    client.load_table_from_dataframe(
        df, TABLE_ID, job_config=config, location=LOCATION
    ).result()
    return client.get_table(TABLE_ID)


def scanned_mb(client: bigquery.Client, where: str = "") -> float:
    """Ask BigQuery how much data a query would read, without running it."""
    sql = f"""
        SELECT region, AVG(demand_mw) AS avg_demand_mw
        FROM `{TABLE_ID}` {where}
        GROUP BY region
    """
    config = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
    job = client.query(sql, job_config=config, location=LOCATION)
    return job.total_bytes_processed / 1e6


def main() -> None:
    df = read_clean_data()
    client = bigquery.Client(project=PROJECT_ID)
    table = load(client, df)

    if table.num_rows != len(df):
        raise SystemExit(f"Row mismatch: sent {len(df):,}, found {table.num_rows:,}")

    full = scanned_mb(client)
    month = scanned_mb(client, "WHERE year_month = 202607")

    print("\nSummary")
    print(f"  Rows in BigQuery:     {table.num_rows:,}")
    print(f"  Table size:           {table.num_bytes / 1e6:.1f} MB")
    print(f"  Table expires:        {table.expires or 'never'}")
    print(f"  Scan, whole table:    {full:.2f} MB")
    print(f"  Scan, July 2026 only: {month:.2f} MB")
    if full:
        print(f"  Data scanned is {100 * (1 - month / full):.0f}% lower with the partition filter")


if __name__ == "__main__":
    main()
