import altair as alt
import pydeck as pdk
import streamlit as st

import charts
import store

meta, t = store.require_insights()
histogram, routes = t["histogram"], t["routes"]
years = sorted(histogram["year"].unique().tolist())
year = st.selectbox("Year", years[::-1])
chosen = histogram[histogram["year"] == year]

left, right = st.columns(2)
for column, measure, title, unit in (
    (left, "minutes", "How long rides last", "Minutes (61 = over an hour)"),
    (right, "km", "How far apart start and end are", "Kilometres, straight line (8 = further)"),
):
    with column:
        st.subheader(title)
        part = chosen[chosen["measure"] == measure]
        part = part.assign(share=part["trips"] / part["trips"].sum())
        charts.show(
            charts.bars(part[["bucket", "share"]], "bucket:O", "share:Q", x_title=unit).encode(
                y=alt.Y("share:Q", title="Share of trips", axis=alt.Axis(format="%"))
            ),
            title,
        )

names = t["stations"].set_index("station_id")
top = routes[routes["year"] == year].sort_values("trips", ascending=False).head(100).copy()
top["route"] = top["start_station_id"].map(names["name"]) + " → " + top["end_station_id"].map(names["name"])

st.subheader("Busiest routes")
charts.show(
    charts.bars(top.head(15)[["route", "trips"]], "trips:Q", "route:N", x_title="Trips", sort=None).encode(
        y=alt.Y("route:N", sort="-x", title=None, axis=alt.Axis(labelLimit=320))
    ),
    "The fifteen most ridden station pairs",
)

st.subheader("Top 100 routes on the map")
for side in ("start", "end"):
    top[f"{side}_position"] = [[names.loc[s, "lon"], names.loc[s, "lat"]] for s in top[f"{side}_station_id"]]
st.pydeck_chart(
    pdk.Deck(
        layers=[
            pdk.Layer(
                "ArcLayer",
                top[["route", "trips", "start_position", "end_position"]],
                get_source_position="start_position",
                get_target_position="end_position",
                get_width="1 + trips / 150",
                get_source_color=[0, 168, 136, 160],
                get_target_color=[231, 102, 36, 160],
                pickable=True,
            )
        ],
        initial_view_state=pdk.ViewState(latitude=59.92, longitude=10.74, zoom=11.5, pitch=40),
        map_style=None,
        tooltip={"text": "{route}\n{trips} trips"},
    ),
    alt="Arcs between the hundred most ridden station pairs",
)
st.caption("Each arc runs from the green end (start) to the orange end (finish).")
charts.limits(
    "Only start and end are recorded, not the route ridden.",
    "Trips cannot be linked to riders or to individual bikes.",
)
