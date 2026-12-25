"""Cached data loading shared by the pages."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import data
from oslo_bikes import gbfs

REFRESH_SECONDS = 60


def insights_dir() -> Path:
    return Path(os.getenv("DASHBOARD_INSIGHTS_DIR") or Path(__file__).resolve().parent / "insights")


@st.cache_data
def _load(folder: str, built: float) -> tuple[dict, dict[str, pd.DataFrame]]:
    meta = json.loads((Path(folder) / "meta.json").read_text(encoding="utf-8"))
    return meta, {path.stem: pd.read_parquet(path) for path in Path(folder).glob("*.parquet")}


def insights_tables() -> tuple[dict, dict[str, pd.DataFrame]] | None:
    """The built summary tables, or None before `scripts/build_insights.py` has run."""
    meta = insights_dir() / "meta.json"
    if not meta.exists():
        return None
    return _load(str(insights_dir()), meta.stat().st_mtime)


def require_insights() -> tuple[dict, dict[str, pd.DataFrame]]:
    loaded = insights_tables()
    if loaded is None:
        st.info("No summary tables yet. Run `python scripts/build_insights.py` in `databricks/`.")
        st.stop()
    return loaded


# The cache expires just before the next timed rerun, so every tick fetches again.
@st.cache_data(ttl=REFRESH_SECONDS - 5)
def live() -> tuple[pd.DataFrame, datetime]:
    stations = data.live_stations(gbfs.fetch_feed("station_status"), gbfs.fetch_feed("station_information"))
    return stations, datetime.now(UTC)


@st.cache_data(ttl=600)
def marts(source: str):
    return data.load_snapshot() if source == "snapshot" else data.load_snowflake()
