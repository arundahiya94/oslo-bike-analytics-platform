import streamlit as st

import charts
import insights
import store
import weather

meta, t = store.require_insights()
if "weather" not in t:
    st.info("No weather data in the summary tables. Run the build script with internet access.")
    st.stop()

daily = insights.complete_days(t["daily"], t["hourly"])
compared = insights.against_baseline(daily)
st.write(
    "Each day is compared with the median ordinary day of the same kind (weekday or weekend) "
    "within three weeks of it, so the season does not distort the result."
)

effects = insights.weather_effects(compared, t["weather"])
for factor, group in effects.groupby("factor", sort=False):
    st.subheader(factor)
    charts.show(
        charts.signed_bars(group, "group", "change", title="Against comparable days", value_format="+.0%"),
        f"Change in daily trips by {factor.lower()}",
    )
    st.caption(" · ".join(f"{r.group}: {r.days} days" for r in group.itertuples()))

st.subheader("Public holidays")
holidays = compared.dropna(subset=["holiday", "ratio"]).assign(change=lambda f: f["ratio"] - 1)
holidays["label"] = holidays["holiday"] + " " + holidays["date"].dt.strftime("%Y-%m-%d")
charts.show(
    charts.signed_bars(holidays, "label", "change", title="Against comparable days", value_format="+.0%"),
    "Most public holidays have fewer trips than comparable days",
)

st.caption(
    "Rain: daily total; dry is under 0.5 mm, wet over 5 mm. Temperature: daily mean against the surrounding "
    f"six weeks. Wind: daily maximum; calm under 4 m/s, windy over 7 m/s. {weather.ATTRIBUTION}"
)
charts.limits(
    "These are associations. Rain, cold and wind often come together.",
    "Weather is one value per day for the whole city.",
)
