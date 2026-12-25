"""Oslo city bike availability dashboard: `streamlit run dashboard/app.py`."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
for path in (str(HERE), str(HERE.parent / "src")):
    if path not in sys.path:
        sys.path.insert(0, path)

import data  # noqa: E402
from oslo_bikes import gbfs  # noqa: E402

REFRESH_SECONDS = 60


# The cache expires just before the next timed rerun, so every tick fetches again.
@st.cache_data(ttl=REFRESH_SECONDS - 5)
def live() -> tuple[object, datetime]:
    stations = data.live_stations(
        gbfs.fetch_feed("station_status"), gbfs.fetch_feed("station_information")
    )
    return stations, datetime.now(UTC)


@st.cache_data(ttl=600)
def history(source: str):
    return data.load_snapshot() if source == "snapshot" else data.load_snowflake()


@st.fragment(run_every=REFRESH_SECONDS)
def live_page() -> None:
    st.header("Live stations")
    try:
        stations, fetched_at = live()
    except Exception as exc:  # the page should explain a feed outage, not crash
        st.error(f"Could not read the live feed: {exc}")
        return
    st.caption(f"Fetched {fetched_at:%H:%M:%S} UTC. Refreshes every {REFRESH_SECONDS} seconds.")
    left, middle, right = st.columns(3)
    left.metric("Stations", len(stations))
    middle.metric("Bikes available", int(stations["num_bikes_available"].sum()))
    right.metric("Empty stations", int((stations["num_bikes_available"] == 0).sum()))
    st.map(stations, latitude="lat", longitude="lon", color="color", size=30)
    st.caption("Red: no bikes. Orange: 1-2 bikes. Green: 3 or more. Source: Entur GBFS.")
    st.dataframe(
        stations[["name", "num_bikes_available", "num_docks_available", "is_renting"]].sort_values(
            "num_bikes_available"
        ),
        hide_index=True,
    )


def load_history():
    source = data.choose_source()
    if source is None:
        st.info(
            "No historical data yet. Run the pipeline, then export a snapshot or set Snowflake variables."
        )
        return None
    try:
        frames, label = history(source)
    except Exception as exc:
        st.error(f"Could not load data from {source}: {exc}")
        return None
    st.caption(label)
    return frames


def hourly_page() -> None:
    st.header("Availability by hour of day")
    frames = load_history()
    if frames is None:
        return
    hourly = data.weighted_share(frames["hourly"], ["report_hour"], "share_with_bikes")
    st.bar_chart(
        hourly,
        x="report_hour",
        y="share_with_bikes",
        x_label="Hour (Oslo time)",
        y_label="Share of snapshots with a bike",
    )


def uptime_page() -> None:
    st.header("Uptime and availability by station")
    frames = load_history()
    if frames is None:
        return
    daily = frames["daily"]
    keys = ["station_id", "station_name"]
    table = data.weighted_share(daily, keys, "uptime_share").merge(
        data.weighted_share(daily, keys, "availability_share")[[*keys, "availability_share"]], on=keys
    )
    st.dataframe(table.sort_values("availability_share"), hide_index=True)


def freshness_page() -> None:
    st.header("Data freshness")
    frames = load_history()
    if frames is None:
        return
    daily = frames["daily"]
    st.metric("Latest report in the marts (UTC)", str(daily["last_reported_at"].max()))
    per_day = daily.groupby("report_date", as_index=False)["snapshot_count"].sum()
    st.bar_chart(per_day, x="report_date", y="snapshot_count", y_label="Snapshots loaded")


PAGES = {
    "Live map": live_page,
    "By hour": hourly_page,
    "By station": uptime_page,
    "Freshness": freshness_page,
}

st.set_page_config(page_title="Oslo bike availability", layout="wide")
st.title("Oslo bike availability")
PAGES[st.sidebar.radio("Page", list(PAGES))]()
