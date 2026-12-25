import streamlit as st

import charts
import insights
import store

meta, t = store.require_insights()
daily = insights.complete_days(t["daily"], t["hourly"])
year = int(daily["date"].dt.year.max())
this_year = daily[daily["date"].dt.year == year]
stations = t["stations"].set_index("station_id")

st.caption(
    f"Trips from {meta['first_day']} to {meta['last_day']}. Built {meta['built_at'][:10]} from trip files "
    "with pandas, not by the Databricks pipeline."
)
histogram = t["histogram"]
with st.container(horizontal=True):
    st.metric("Trips", f"{meta['trips']:,}", border=True)
    st.metric(f"Trips per day, {year}", f"{this_year['trips'].mean():,.0f}", border=True)
    minutes = insights.median_bucket(histogram[histogram["measure"] == "minutes"])
    st.metric("Median ride", f"{minutes:.0f}-{minutes + 1:.0f} min", border=True)
    st.metric("Stations used", f"{len(stations):,}", border=True)


def finding(title: str, evidence: str, action: str) -> None:
    with st.container(border=True):
        st.subheader(title)
        st.write(evidence)
        st.markdown(f"**Suggested action:** {action}")


# 1. daily peaks
hourly = t["hourly"]
working = insights.day_type(hourly["date"]) == "Weekday"
by_hour = hourly[working].groupby("hour")["trips"].sum()
share = by_hour / by_hour.sum()
morning, evening = int(share.loc[5:11].idxmax()), int(share.loc[12:20].idxmax())
finding(
    "Weekdays have two sharp peaks",
    f"{share[morning]:.0%} of weekday trips start at {morning:02d}:00 and {share[evening]:.0%} at "
    f"{evening:02d}:00.",
    f"Have stations restocked before {morning - 1:02d}:00; a truck arriving at {morning:02d}:00 is late.",
)

# 2. season
month = daily.groupby(daily["date"].dt.month_name(), sort=False)["trips"].mean()
finding(
    "Demand is highly seasonal",
    f"{month.idxmax()} averages {month.max():,.0f} trips a day, {month.idxmin()} {month.min():,.0f}.",
    "Plan bikes in service, truck shifts and maintenance around the season, not a yearly average.",
)

# 3. weather
if "weather" in t:
    effects = insights.weather_effects(insights.against_baseline(daily), t["weather"])
    rain = effects[effects["factor"] == "Rain"].set_index("group")
    if {"Dry", "Wet"} <= set(rain.index):
        finding(
            "Rain cuts demand",
            f"Days with more than 5 mm of rain run {rain.loc['Wet', 'change']:+.0%} against comparable days, "
            f"dry days {rain.loc['Dry', 'change']:+.0%} ({rain.loc['Wet', 'days']} wet days).",
            "Use the forecast when planning the next day's truck rounds.",
        )

# 4. stations that run short
profile = insights.typical_day(t["station_hour"], daily, [year], insights.SEASONS, "Weekday")
need = insights.bikes_needed(profile).sort_values("bikes_needed", ascending=False).head(3)
names = ", ".join(
    f"{stations.loc[r.station_id, 'name']} (about {r.bikes_needed:.0f} bikes)" for r in need.itertuples()
)
finding(
    "Some stations empty every weekday unless restocked",
    f"On an average {year} weekday these need the most bikes at 05:00 to get through the day: {names}.",
    "Stock these overnight first.",
)

# 5. concentration
departures = t["station_day"].groupby("station_id")["trips"].sum().sort_values(ascending=False)
busiest = departures.head(50).sum() / departures.sum()
finding(
    "A minority of stations carries much of the traffic",
    f"The 50 busiest of {len(departures)} stations account for {busiest:.0%}"
    " of departures.",
    "Prioritise maintenance and availability checks there.",
)

# 6. growth, once there is something to compare
yoy = insights.year_over_year(t["daily"])
if len(yoy) > 1:
    last, before = yoy.iloc[-1], yoy.iloc[-2]
    finding(
        "Change since last year",
        f"{int(last['year'])} is {last['change']:+.0%} against {int(before['year'])} for the same dates.",
        "See Demand and seasons for the like-for-like view before reading this as rider growth.",
    )

charts.limits(
    "Trips are rides that happened. A rider who found an empty station leaves no record.",
    "Bikes moved by trucks are not in the data, so 'bikes needed' assumes no restocking during the day.",
    "Weather effects are associations.",
)
