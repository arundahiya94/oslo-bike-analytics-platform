import json
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from conftest import fixture_text
from streamlit.testing.v1 import AppTest

import build_insights
import data
from oslo_bikes import gbfs, trips

APP = str(Path(__file__).parents[1] / "dashboard" / "app.py")
PAGES = ["summary", "demand", "weather_calendar", "stations", "routes", "now", "reliability", "pipeline"]
STATIONS = [
    s["station_id"].split(":")[-1] for s in json.loads(fixture_text("station_status"))["data"]["stations"]
]


def synthetic_csv(path: Path, start: str, days: int) -> None:
    """Made-up rides between the fixture stations, for tests only; never shown as results."""
    rows = []
    for offset, day in enumerate(pd.date_range(start, periods=days, tz="UTC")):
        for n, hour in enumerate((6, 7, 7, 13, 15, 15, 22)):
            begun = day + pd.Timedelta(hours=hour, minutes=offset % 50)
            origin, target = STATIONS[n % 3], STATIONS[(n + 1 + offset) % 3]
            rows.append(
                [begun, begun + pd.Timedelta(minutes=8), 480]
                + [origin, f"Station {origin}", "", 59.91, 10.75]
                + [target, f"Station {target}", "", 59.92, 10.76]
            )
    pd.DataFrame(rows, columns=trips.CSV_COLUMNS).to_csv(path, index=False)


def fake_weather(start, end):
    dates = pd.date_range(start, end)
    return pd.DataFrame(
        {
            "date": dates,
            "temperature": [10 + (i % 9) for i in range(len(dates))],
            "precipitation": [(0, 2, 9)[i % 3] for i in range(len(dates))],
            "wind": [(3, 5, 8)[i % 3] for i in range(len(dates))],
        }
    )


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("built")
    (root / "trips").mkdir()
    synthetic_csv(root / "trips" / "2025_03.csv", "2025-03-01", 60)
    synthetic_csv(root / "trips" / "2026_03.csv", "2026-03-01", 60)
    gbfs.poll(gbfs.write_to_directory(str(root / "landing")), fetch=fixture_text)
    meta = build_insights.build(root / "trips", root / "landing", root / "insights", fake_weather)
    assert meta["trips"] == 2 * 60 * 7
    return root / "insights"


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path, built):
    """No network, no Snowflake, no real data."""
    st.cache_data.clear()
    monkeypatch.setattr(gbfs, "fetch_feed", fixture_text)
    monkeypatch.setenv("DASHBOARD_INSIGHTS_DIR", str(built))
    monkeypatch.setenv("DASHBOARD_SNAPSHOT_DIR", str(tmp_path))
    monkeypatch.setenv("DASHBOARD_USERS_DB", str(tmp_path / "users.db"))
    for name in ("DASHBOARD_SOURCE", "SNOWFLAKE_ACCOUNT", "DASHBOARD_ADMIN_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def sign_in(username, password):
    app = AppTest.from_file(APP, default_timeout=90).run()
    app.text_input[0].set_value(username)
    app.text_input[1].set_value(password)
    app.button[0].click().run()
    return app


def test_nothing_is_shown_before_signing_in():
    app = AppTest.from_file(APP, default_timeout=90).run()
    assert [t.value for t in app.title] == ["Sign in"]
    assert not app.metric


def test_wrong_password_is_refused():
    app = sign_in("admin", "nope")
    assert app.error[0].value == "Wrong user name or password."
    assert "role" not in app.session_state


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_for_the_admin(page):
    app = sign_in("admin", "root")
    app.switch_page(f"app_pages/{page}.py").run()
    assert not app.exception
    assert not app.error


@pytest.mark.parametrize("page", ["summary", "demand", "reliability"])
def test_pages_say_when_the_tables_are_not_built(page, monkeypatch, tmp_path):
    monkeypatch.setenv("DASHBOARD_INSIGHTS_DIR", str(tmp_path / "missing"))
    app = sign_in("viewer", "viewer")
    app.switch_page(f"app_pages/{page}.py").run()
    assert not app.exception
    assert "build_insights" in app.info[0].value


def test_viewer_cannot_open_the_pipeline_page():
    app = sign_in("viewer", "viewer")
    with pytest.raises(ValueError, match="Could not find a navigation page"):
        app.switch_page("app_pages/pipeline.py")


def test_admin_sees_the_pipeline_page():
    app = sign_in("admin", "root")
    app.switch_page("app_pages/pipeline.py").run()
    assert "Rows read" in [m.label for m in app.metric]


def test_shares_are_weighted_by_snapshot_count():
    frame = pd.DataFrame({"k": ["a", "a"], "snapshot_count": [1, 3], "share": [1.0, 0.0]})
    assert data.weighted_share(frame, ["k"], "share")["share"].tolist() == [0.25]
