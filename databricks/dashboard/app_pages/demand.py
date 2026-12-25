import calendar

import altair as alt
import pandas as pd
import streamlit as st

import calendar_no
import charts
import insights
import store

MONTHS = [calendar.month_abbr[m] for m in range(1, 13)]

meta, t = store.require_insights()
daily = insights.complete_days(t["daily"], t["hourly"])
years = sorted(daily["date"].dt.year.unique().tolist())

with st.container(horizontal=True):
    chosen_years = st.pills("Years", years, selection_mode="multi", default=years[-3:])
    seasons = st.pills("Seasons", insights.SEASONS, selection_mode="multi", default=list(insights.SEASONS))
if not chosen_years or not seasons:
    st.info("Pick at least one year and one season.")
    st.stop()


def selected(frame: pd.DataFrame) -> pd.DataFrame:
    dates = frame["date"]
    return frame[
        dates.dt.year.isin(chosen_years) & dates.dt.month.map(insights.SEASON_OF_MONTH).isin(seasons)
    ]


days = selected(daily)

st.subheader("Average trips per day, by month")
monthly = (
    days.assign(year=days["date"].dt.year.astype(str), month=days["date"].dt.month)
    .groupby(["year", "month"], as_index=False)["trips"]
    .mean()
    .round(0)
)
monthly["name"] = monthly["month"].map(lambda m: calendar.month_abbr[m])
charts.show(
    charts.line(monthly, "name:O", "trips:Q", "year:N", y_title="Trips per day").encode(
        x=alt.X("name:O", sort=MONTHS, title=None, axis=alt.Axis(labelAngle=0))
    ),
    "Average daily trips for each month, one line per year",
)

if len(years) > 1:
    st.subheader("Year on year, same dates")
    like_for_like = st.toggle("Only stations present in every year", value=True)
    station_day = t["station_day"]
    if like_for_like:
        station_day = station_day[
            station_day["station_id"].isin(insights.stations_in_every_year(station_day))
        ]
    totals = station_day.groupby("date", as_index=False)["trips"].sum()
    st.dataframe(
        insights.year_over_year(totals),
        hide_index=True,
        column_config={
            "year": st.column_config.NumberColumn("Year", format="%d"),
            "trips": st.column_config.NumberColumn("Trips to the same date", format="localized"),
            "change": st.column_config.NumberColumn("Change", format="percent"),
        },
    )
else:
    st.info("Year-on-year comparison appears when a second year of trip files is added.")

st.subheader("Every day")
holidays = {}
for year in chosen_years:
    holidays.update(calendar_no.holidays(int(year)))
marked = days.assign(holiday=days["date"].dt.date.map(holidays))
base = alt.Chart(marked).encode(x=alt.X("date:T", title=None), y=alt.Y("trips:Q", title="Trips"))
points = (
    base.transform_filter(alt.datum.holiday != None)  # noqa: E711 (Vega expression)
    .mark_point(filled=True, size=60, color=charts.colors()[1])
    .encode(tooltip=["date:T", "holiday:N", "trips:Q"])
)
charts.show(
    base.mark_line(strokeWidth=1.5, color=charts.colors()[0]).encode(tooltip=["date:T", "trips:Q"]) + points,
    "Daily trips over time with public holidays marked",
)
st.caption("Dots mark public holidays.")

st.subheader("When in the week")
hourly = selected(t["hourly"])
weekday_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
number_of_days = days["date"].dt.day_name().value_counts()
grid = (
    hourly.assign(weekday=hourly["date"].dt.day_name())
    .groupby(["weekday", "hour"], as_index=False)["trips"]
    .sum()
)
grid["trips"] = (grid["trips"] / grid["weekday"].map(number_of_days)).round(0)
ramp = ["#0e3d7e", "#338ced", "#cce3fd"] if charts.dark() else ["#cce3fd", "#338ced", "#0e3d7e"]
charts.show(
    alt.Chart(grid)
    .mark_rect(stroke=None)
    .encode(
        x=alt.X("hour:O", title="Hour (Oslo time)"),
        y=alt.Y("weekday:N", sort=weekday_names, title=None),
        color=alt.Color("trips:Q", title="Trips per hour", scale=alt.Scale(range=ramp)),
        tooltip=["weekday", "hour", "trips"],
    ),
    "Weekdays peak in the morning and late afternoon, weekends in the early afternoon",
)

charts.limits(
    "A few years show a repeating season but are too few to forecast a trend.",
    "A change in total trips can come from more stations or bikes, not only more riders.",
)
