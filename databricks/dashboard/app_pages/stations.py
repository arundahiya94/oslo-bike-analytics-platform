import altair as alt
import pydeck as pdk
import streamlit as st

import charts
import insights
import store

meta, t = store.require_insights()
daily = insights.complete_days(t["daily"], t["hourly"])
stations = t["stations"]
years = sorted(daily["date"].dt.year.unique().tolist())
WINDOWS = {
    "Morning 07-09": range(7, 9),
    "Midday 10-14": range(10, 14),
    "Afternoon 15-18": range(15, 18),
    "Whole day": range(24),
}

with st.container(horizontal=True):
    year = st.selectbox("Year", years[::-1])
    season = st.selectbox("Season", ["All seasons", *insights.SEASONS])
    kind = st.segmented_control(
        "Day", ["Weekday", "Weekend"], default="Weekday", help="Holidays count as weekend."
    )
    window = st.selectbox("Time window", list(WINDOWS))

seasons = insights.SEASONS if season == "All seasons" else [season]
profile = insights.typical_day(t["station_hour"], daily, [year], seasons, kind or "Weekday")
if profile.empty:
    st.info("No trips for this selection.")
    st.stop()

flow = profile[profile["hour"].isin(WINDOWS[window])].groupby("station_id")[["departures", "arrivals"]].sum()
flow["net"] = flow["arrivals"] - flow["departures"]
flow = flow.round(1).reset_index().merge(stations, on="station_id")

st.subheader("Where bikes pile up and where they run out")
below, above = charts.diverging()
flow["color"] = [
    [int(c[i : i + 2], 16) for i in (1, 3, 5)] + [200]
    for c in (above if net >= 0 else below for net in flow["net"])
]
flow["radius"] = 40 + 260 * (flow["net"].abs() / max(flow["net"].abs().max(), 1)) ** 0.5
st.pydeck_chart(
    pdk.Deck(
        layers=[
            pdk.Layer(
                "ScatterplotLayer",
                flow[["lon", "lat", "color", "radius", "name", "net", "departures", "arrivals"]],
                get_position=["lon", "lat"],
                get_fill_color="color",
                get_radius="radius",
                pickable=True,
            )
        ],
        initial_view_state=pdk.ViewState(latitude=59.92, longitude=10.75, zoom=11.3),
        map_style=None,
        tooltip={"text": "{name}\nnet {net}\nleaving {departures}, arriving {arrivals}"},
    ),
    alt="Map of stations gaining (blue) or losing (red) bikes in the chosen time window",
)
st.caption("Blue: more bikes arrive than leave. Red: more leave than arrive. Size shows how many.")

left, right = st.columns(2)
for column, title, subset in (
    (left, "Losing most bikes", flow.nsmallest(10, "net")),
    (right, "Gaining most bikes", flow.nlargest(10, "net")),
):
    with column:
        st.subheader(title)
        charts.show(
            charts.signed_bars(subset, "name", "net", title="Net bikes, average day", value_format="+.1f"),
            f"Stations {title.lower()} in this window",
        )

st.subheader("Stock needed at 05:00")
need = insights.bikes_needed(profile).merge(stations, on="station_id")
need["of_capacity"] = need["bikes_needed"] / need["capacity"].astype("float")
st.dataframe(
    need.sort_values("bikes_needed", ascending=False).head(25)[
        ["name", "bikes_needed", "capacity", "of_capacity"]
    ],
    hide_index=True,
    column_config={
        "name": "Station",
        "bikes_needed": st.column_config.NumberColumn("Bikes needed", format="%.0f"),
        "capacity": "Docks",
        "of_capacity": st.column_config.ProgressColumn(
            "Share of docks", format="percent", min_value=0, max_value=1
        ),
    },
)
st.caption("Bikes a station must hold at 05:00 to get through an average day of this kind without a truck.")

st.subheader("One station")
names = stations.sort_values("name").set_index("station_id")["name"]
default = need.sort_values("bikes_needed", ascending=False)["station_id"].iloc[0]
station = st.selectbox("Station", names.index, index=names.index.get_loc(default), format_func=names.get)
one = profile[profile["station_id"] == station]
long = one.melt("hour", ["departures", "arrivals"], var_name="direction", value_name="trips").round(2)
charts.show(
    charts.line(
        long, "hour:Q", "trips:Q", "direction:N", x_title="Hour (Oslo time)", y_title="Trips per hour"
    ),
    "Departures and arrivals through a typical day at this station",
)
from_five = [(hour + 5) % 24 for hour in range(24)]
running = one.set_index("hour")[["departures", "arrivals"]].reindex(from_five, fill_value=0)
running = (running["arrivals"] - running["departures"]).cumsum().rename("change").reset_index()
running["order"] = range(len(running))
charts.show(
    alt.Chart(running)
    .mark_area(color=charts.colors()[0], opacity=0.35, line={"color": charts.colors()[0]})
    .encode(
        x=alt.X("hour:O", sort=alt.SortField("order"), title="Hour, from 05:00"),
        y=alt.Y("change:Q", title="Net bikes since 05:00"),
        tooltip=["hour", alt.Tooltip("change:Q", format="+.1f")],
    ),
    "Running change in bikes at this station from 05:00",
)

charts.limits(
    "Truck movements are not in the data: this is what riders alone would do.",
    "Where a station is often empty, departures understate how many people wanted a bike.",
)
