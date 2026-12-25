"""Oslo city bike dashboard: `streamlit run dashboard/app.py`."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
for path in (str(HERE), str(HERE.parent / "src")):
    if path not in sys.path:
        sys.path.insert(0, path)

import auth  # noqa: E402

st.set_page_config(page_title="Oslo bike share", page_icon=":material/pedal_bike:", layout="wide")


def page(name: str, title: str, icon: str) -> st.Page:
    return st.Page(f"app_pages/{name}.py", title=title, icon=f":material/{icon}:")


role = st.session_state.get("role")
if role is None:
    auth.ensure_users()
    current = st.navigation([page("login", "Sign in", "login")], position="hidden")
else:
    sections = {
        "Insights": [
            page("summary", "Summary", "dashboard"),
            page("demand", "Demand and seasons", "show_chart"),
            page("weather_calendar", "Weather and calendar", "rainy"),
            page("stations", "Stations and rebalancing", "swap_horiz"),
            page("routes", "Trips and routes", "route"),
        ],
        "Operations": [
            page("now", "Right now", "location_on"),
            page("reliability", "Reliability", "verified"),
        ],
    }
    if role == "admin":
        sections["Admin"] = [page("pipeline", "Pipeline", "account_tree")]
    current = st.navigation(sections)
    with st.sidebar:
        st.caption(f"Signed in as {role}")
        if st.button("Sign out", icon=":material/logout:"):
            del st.session_state["role"]
            st.rerun()

st.title(current.title)
current.run()
