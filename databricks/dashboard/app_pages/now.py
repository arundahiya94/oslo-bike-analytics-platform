from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import charts
import insights
import store


def typical_profile(now: datetime) -> pd.DataFrame | None:
    """Usual flow for this season and kind of day, across all years."""
    loaded = store.insights_tables()
    if loaded is None:
        return None
    _, t = loaded
    daily = insights.complete_days(t["daily"], t["hourly"])
    years = daily["date"].dt.year.unique().tolist()
    kind = insights.day_type(pd.Series([now.date()])).iloc[0]
    season = insights.SEASON_OF_MONTH[now.month]
    return insights.typical_day(t["station_hour"], daily, years, [season], kind)


@st.fragment(run_every=store.REFRESH_SECONDS)
def live_view() -> None:
    try:
        stations, fetched_at = store.live()
    except Exception as exc:  # the page should explain a feed outage, not crash
        st.error(f"Could not read the live feed: {exc}")
        return
    st.caption(f"Fetched {fetched_at:%H:%M:%S} UTC. Refreshes every {store.REFRESH_SECONDS} seconds.")
    with st.container(horizontal=True):
        st.metric("Stations", len(stations), border=True)
        st.metric("Bikes available", int(stations["num_bikes_available"].sum()), border=True)
        st.metric("Empty stations", int((stations["num_bikes_available"] == 0).sum()), border=True)
    st.map(stations, latitude="lat", longitude="lon", color="color", size=30)
    st.caption("Red: no bikes. Orange: 1-2 bikes. Green: 3 or more. Source: Entur GBFS.")

    st.subheader("Likely to run short in the next 2 hours")
    now = datetime.now(ZoneInfo(insights.TZ))
    profile = typical_profile(now)
    if profile is None:
        st.info("Needs the summary tables built from trip history.")
    else:
        live = stations.assign(station_id=stations["station_id"].str.split(":").str[-1])
        risky = insights.at_risk(live, profile, now.hour)
        if risky.empty:
            st.success("No station is expected to run out, based on the usual flow for this hour.")
        else:
            st.dataframe(
                risky[["name", "num_bikes_available", "departures", "arrivals", "expected_bikes"]],
                hide_index=True,
                column_config={
                    "name": "Station",
                    "num_bikes_available": "Bikes now",
                    "departures": st.column_config.NumberColumn("Usually leave", format="%.1f"),
                    "arrivals": st.column_config.NumberColumn("Usually arrive", format="%.1f"),
                    "expected_bikes": st.column_config.NumberColumn("Expected", format="%.1f"),
                },
            )
    with st.expander("All stations"):
        st.dataframe(
            stations[["name", "num_bikes_available", "num_docks_available", "is_renting"]].sort_values(
                "num_bikes_available"
            ),
            hide_index=True,
            column_config={
                "name": "Station",
                "num_bikes_available": "Bikes",
                "num_docks_available": "Free docks",
                "is_renting": "Renting",
            },
        )


live_view()
charts.limits(
    "The 'usual' flow is an average; today's weather or an event can change it.",
    "A truck already on its way is not known here.",
)
