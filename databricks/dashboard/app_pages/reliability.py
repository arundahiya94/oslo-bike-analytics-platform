import streamlit as st

import charts
import data
import insights
import store

meta, t = store.require_insights()
coverage = t.get("coverage")
st.write("How often stations are empty or full, measured from the live readings this project has collected.")

if coverage is None:
    st.info(
        "No collected readings yet. Run `scripts/poll_and_upload.py --local-dir ./data/landing`, "
        "then rebuild."
    )
else:
    with st.container(horizontal=True):
        st.metric("Readings", f"{int(coverage['polls'].sum()):,}", border=True)
        st.metric("Hours covered", len(coverage), border=True)
        st.metric("Days covered", coverage["date"].nunique(), border=True)

    if not insights.enough_coverage(coverage):
        st.info(
            "Rankings appear after at least 48 hours of readings across 2 days. A few hours, say one night, "
            "would not represent how stations behave."
        )
        st.progress(min(len(coverage) / 48, 1.0), text=f"{len(coverage)} of 48 hours")
    else:
        r = t["reliability"]
        by_hour = r.groupby("hour", as_index=False)[["snapshots", "empty", "full"]].sum()
        long = by_hour.assign(
            Empty=by_hour["empty"] / by_hour["snapshots"], Full=by_hour["full"] / by_hour["snapshots"]
        ).melt("hour", ["Empty", "Full"], var_name="state", value_name="share")
        st.subheader("Share of stations empty or full, by hour")
        charts.show(
            charts.line(long, "hour:Q", "share:Q", "state:N", x_title="Hour (Oslo time)", y_title="Share"),
            "Share of readings with an empty or full station by hour of day",
        )

        st.subheader("Where empty stations hurt most")
        station = r.groupby("station_id")[["snapshots", "empty", "full"]].sum()
        station["empty_share"] = station["empty"] / station["snapshots"]
        station["full_share"] = station["full"] / station["snapshots"]
        daily = insights.complete_days(t["daily"], t["hourly"])
        per_day = t["station_day"].groupby("station_id")["trips"].sum() / len(daily)
        station["trips_per_day"] = per_day
        station["priority"] = station["empty_share"] * station["trips_per_day"]
        table = station.join(t["stations"].set_index("station_id")["name"]).sort_values(
            "priority", ascending=False
        )
        st.dataframe(
            table[["name", "empty_share", "full_share", "trips_per_day", "priority"]].head(30),
            hide_index=True,
            column_config={
                "name": "Station",
                "empty_share": st.column_config.NumberColumn("Empty", format="percent"),
                "full_share": st.column_config.NumberColumn("Full", format="percent"),
                "trips_per_day": st.column_config.NumberColumn("Usual departures a day", format="%.1f"),
                "priority": st.column_config.NumberColumn("Priority", format="%.1f"),
            },
        )
        st.caption("Priority = share of time empty x usual departures a day.")

source = data.choose_source()
if source:
    st.subheader("From the warehouse marts")
    try:
        frames, label = store.marts(source)
    except Exception as exc:
        st.error(f"Could not load data from {source}: {exc}")
    else:
        st.caption(label)
        uptime = data.weighted_share(frames["daily"], ["station_id", "station_name"], "uptime_share")
        st.dataframe(uptime.sort_values("uptime_share"), hide_index=True)

charts.limits(
    "Readings are samples; a station can empty and refill between two of them.",
    "Gaps in collection are not counted either way.",
)
