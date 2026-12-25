import json
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from conftest import fixture_csv, fixture_text
from streamlit.testing.v1 import AppTest

import data
from oslo_bikes import gbfs

APP = str(Path(__file__).parents[1] / "dashboard" / "app.py")


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """No network, no Snowflake and no real snapshot."""
    st.cache_data.clear()
    monkeypatch.setattr(gbfs, "fetch_feed", fixture_text)
    monkeypatch.setenv("DASHBOARD_SNAPSHOT_DIR", str(tmp_path))
    monkeypatch.setenv("DASHBOARD_TRIPS_DIR", str(tmp_path / "trips"))
    monkeypatch.delenv("DASHBOARD_SOURCE", raising=False)
    monkeypatch.delenv("SNOWFLAKE_ACCOUNT", raising=False)
    return tmp_path


def open_page(name):
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.sidebar.radio[0].set_value(name).run()
    assert not app.exception
    return app


def write_snapshot(folder):
    """Synthetic rows for tests only; never shown as results."""
    pd.DataFrame(
        [("s1", "One", "2026-01-01", 10, 1.0, 0.5, "2026-01-01 10:00")],
        columns=[
            "station_id", "station_name", "report_date", "snapshot_count",
            "uptime_share", "availability_share", "last_reported_at",
        ],
    ).to_parquet(folder / "daily.parquet")
    pd.DataFrame(
        [("s1", "2026-01-01", 8, 10, 0.5, 2.0)],
        columns=[
            "station_id", "report_date", "report_hour", "snapshot_count",
            "share_with_bikes", "avg_bikes_available",
        ],
    ).to_parquet(folder / "hourly.parquet")
    (folder / "meta.json").write_text(json.dumps({"exported_at": "2026-01-02T00:00:00+00:00"}))


def test_live_page_shows_the_feed():
    app = open_page("Live map")
    assert app.metric[0].value == "3"


@pytest.mark.parametrize("page", ["By hour", "By station", "Freshness"])
def test_history_pages_say_when_there_is_no_data(page):
    assert "No historical data yet" in open_page(page).info[0].value


@pytest.mark.parametrize("page", ["By hour", "By station", "Freshness"])
def test_history_pages_render_a_snapshot(page, offline):
    write_snapshot(offline)
    app = open_page(page)
    assert not app.error
    assert app.caption[0].value.startswith("Snapshot exported")


def test_trips_page_says_when_there_is_no_data():
    assert "No trip data yet" in open_page("Trips").info[0].value


def test_trips_page_reads_local_files(offline):
    (offline / "trips").mkdir()
    (offline / "trips" / "sample.csv").write_text(fixture_csv(), encoding="utf-8")

    app = open_page("Trips")

    assert app.metric[0].value == "3"
    assert app.caption[0].value.startswith("Computed from local trip files")


def test_local_demand_counts_both_ends_in_oslo_time(offline):
    (offline / "trips").mkdir()
    (offline / "trips" / "sample.csv").write_text(fixture_csv(), encoding="utf-8")

    frames = data.local_demand()

    by_hour = frames["demand_station_hour"]
    assert by_hour["departures"].sum() == by_hour["arrivals"].sum() == 3
    # 22:00 UTC on 31 August is 00:00 on 1 September in Oslo
    assert str(frames["demand_day"]["report_date"].iloc[0]) == "2026-09-01"


def test_shares_are_weighted_by_snapshot_count():
    frame = pd.DataFrame({"k": ["a", "a"], "snapshot_count": [1, 3], "share": [1.0, 0.0]})
    assert data.weighted_share(frame, ["k"], "share")["share"].tolist() == [0.25]
