"""Data access and aggregation for the dashboard. No Streamlit imports, so it is easy to test."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd

SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshot"

TABLES = {
    "daily": "select * from marts.mart_station_daily",
    "hourly": (
        "select station_id, report_date, report_hour, snapshot_count, share_with_bikes,"
        " avg_bikes_available from marts.mart_station_hourly"
    ),
}


def snapshot_dir() -> Path:
    return Path(os.getenv("DASHBOARD_SNAPSHOT_DIR") or SNAPSHOT_DIR)


def choose_source() -> str | None:
    """`DASHBOARD_SOURCE`, else the snapshot if present, else Snowflake if configured."""
    if os.getenv("DASHBOARD_SOURCE"):
        return os.environ["DASHBOARD_SOURCE"]
    if (snapshot_dir() / "meta.json").exists():
        return "snapshot"
    if os.getenv("SNOWFLAKE_ACCOUNT"):
        return "snowflake"
    return None


def query(connection, sql: str) -> pd.DataFrame:
    with connection.cursor() as cursor:
        cursor.execute(sql)
        columns = [column[0].lower() for column in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=columns)


def load_snapshot() -> tuple[dict[str, pd.DataFrame], str]:
    folder = snapshot_dir()
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    frames = {
        name: pd.read_parquet(folder / f"{name}.parquet")
        for name in TABLES
        if (folder / f"{name}.parquet").exists()
    }
    return frames, f"Snapshot exported {meta['exported_at']}"


def load_snowflake() -> tuple[dict[str, pd.DataFrame], str]:
    import snowflake.connector

    connection = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_DBT_USER"],
        password=os.environ["SNOWFLAKE_DBT_PASSWORD"],
        role=os.getenv("SNOWFLAKE_DASHBOARD_ROLE", "OSLO_REPORTER"),
        warehouse=os.getenv("SNOWFLAKE_WAREHOUSE", "OSLO_WH"),
        database=os.getenv("SNOWFLAKE_DATABASE", "OSLO"),
    )
    with connection:
        return {name: query(connection, sql) for name, sql in TABLES.items()}, "Live from Snowflake"


def weighted_share(frame: pd.DataFrame, by: list[str], column: str) -> pd.DataFrame:
    """Average a per-row share, weighting each row by its number of snapshots."""
    weighted = frame.assign(_weighted=frame[column].astype(float) * frame["snapshot_count"])
    grouped = weighted.groupby(by, as_index=False)[["_weighted", "snapshot_count"]].sum()
    grouped[column] = grouped["_weighted"] / grouped["snapshot_count"]
    return grouped.drop(columns="_weighted")


def live_stations(status_body: str, information_body: str) -> pd.DataFrame:
    """Join the two live GBFS feeds into one row per station."""
    status = pd.DataFrame(json.loads(status_body)["data"]["stations"])
    information = pd.DataFrame(json.loads(information_body)["data"]["stations"])
    columns = ["station_id", "num_bikes_available", "num_docks_available", "is_renting"]
    joined = information[["station_id", "name", "lat", "lon"]].merge(status[columns], on="station_id")
    joined["color"] = joined["num_bikes_available"].map(
        lambda bikes: "#d62728" if bikes == 0 else "#ff9f1c" if bikes < 3 else "#2ca02c"
    )
    return joined
