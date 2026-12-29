from pathlib import Path

import streamlit as st

import charts
import data
import store

if st.session_state.get("role") != "admin":
    st.error("This page is for the admin account.")
    st.stop()

ROOT = Path(__file__).resolve().parents[3]
REPO = "https://github.com/arundahiya94/oslo-bike-analytics-platform"
meta, t = store.require_insights()
quality, stations = t["quality"], t["stations"]

st.subheader("Trip files")
with st.container(horizontal=True):
    st.metric("Rows read", f"{int(quality['rows'].sum()):,}", border=True)
    st.metric("Rejected", f"{int(quality['rejected'].sum()):,}", border=True)
    st.metric("Duplicates", f"{int(quality['duplicates'].sum()):,}", border=True)
    st.metric(
        "Stations in the live feed",
        f"{int(stations['capacity'].notna().sum())} of {len(stations)}",
        border=True,
    )
st.dataframe(
    quality[["file", "rows", "valid", "rejected", "duplicates", "first_day", "last_day"]],
    hide_index=True,
    column_config={
        "first_day": st.column_config.DateColumn("First day"),
        "last_day": st.column_config.DateColumn("Last day"),
    },
)
st.write("Days without any trip: " + (", ".join(meta["missing_days"]) or "none"))

st.subheader("Live collection")
coverage = t.get("coverage")
if coverage is None:
    st.info("Nothing collected at the last build.")
else:
    stamped = coverage.assign(time=coverage["date"] + coverage["hour"].astype("timedelta64[h]"))
    last = stamped["time"].max()
    st.write(
        f"{meta['status_polls']:,} readings at the last build; newest hour {last:%Y-%m-%d %H}:00 Oslo time."
    )
    charts.show(
        charts.bars(stamped[["time", "polls"]], "time:T", "polls:Q", y_title="Readings per hour"),
        "Number of live readings collected in each hour",
    )

st.subheader("Pipeline")
st.graphviz_chart(
    """
    digraph { rankdir=LR; node [shape=box];
      "Entur GBFS" -> landing; "Trip CSVs" -> landing;
      landing -> bronze -> silver -> "Snowflake RAW" -> "dbt staging" -> "core" -> "marts";
    }
    """
)
st.table(
    {
        "Part": [
            "Poller",
            "Spark transformations and Delta MERGE",
            "Databricks job",
            "Snowflake and dbt run",
            "Benchmark",
        ],
        "Where it has run": [
            "Local machine",
            "Tests, locally and in CI",
            "Bronze and silver run by hand; job not deployed",
            "Not run yet (dbt parse only)",
            "Not run yet",
        ],
    }
)
st.markdown(f"[CI runs]({REPO}/actions) · [Repository]({REPO})")

architecture = ROOT / "docs" / "architecture.md"
if architecture.exists():
    st.subheader("Design decisions")
    st.markdown(architecture.read_text(encoding="utf-8").split("## Decisions", 1)[-1])

st.subheader("Benchmark: incremental vs full refresh")
reports = sorted((ROOT / "docs" / "benchmarks").glob("*/summary.md"))
if reports:
    for report in reports:
        st.markdown(report.read_text(encoding="utf-8"))
else:
    st.info("TBD (measure after first run).")

st.subheader("Warehouse")
source = data.choose_source()
st.write(f"Connected source: {source}" if source else "No Snowflake connection or snapshot yet.")
