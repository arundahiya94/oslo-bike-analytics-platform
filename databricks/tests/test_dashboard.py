import json
from pathlib import Path

import pandas as pd
import pytest
from conftest import fixture_text
from streamlit.testing.v1 import AppTest

import data
from oslo_bikes import gbfs

APP = str(Path(__file__).parents[1] / "dashboard" / "app.py")


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """No network, no Snowflake and no real snapshot."""
    monkeypatch.setattr(gbfs, "fetch_feed", fixture_text)
    monkeypatch.setenv("DASHBOARD_SNAPSHOT_DIR", str(tmp_path))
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


def test_shares_are_weighted_by_snapshot_count():
    frame = pd.DataFrame({"k": ["a", "a"], "snapshot_count": [1, 3], "share": [1.0, 0.0]})
    assert data.weighted_share(frame, ["k"], "share")["share"].tolist() == [0.25]
