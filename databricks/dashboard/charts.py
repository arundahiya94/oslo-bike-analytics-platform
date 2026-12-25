"""Chart helpers with one palette for light and dark mode."""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st


def dark() -> bool:
    return getattr(st.context.theme, "type", None) == "dark"


def colors() -> list[str]:
    """Categorical slots, always used in this order."""
    return ["#338ced", "#e76624", "#00a888"] if dark() else ["#257de0", "#f47230", "#00b894"]


def diverging() -> tuple[str, str]:
    """(below zero, above zero)."""
    return ("#eb6263", "#338ced") if dark() else ("#ec4647", "#257de0")


def show(chart: alt.Chart, takeaway: str) -> None:
    st.altair_chart(chart, width="stretch", alt=takeaway)


def line(frame: pd.DataFrame, x: str, y: str, series: str | None = None, *, x_title="", y_title=""):
    chart = (
        alt.Chart(frame)
        .mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=40))
        .encode(
            x=alt.X(x, title=x_title or None),
            y=alt.Y(y, title=y_title or None),
            tooltip=list(frame.columns),
        )
    )
    if series:
        return chart.encode(color=alt.Color(series, title=None, scale=alt.Scale(range=colors())))
    return chart.configure_mark(color=colors()[0])


def bars(frame: pd.DataFrame, x: str, y: str, *, x_title="", y_title="", sort=None):
    return (
        alt.Chart(frame)
        .mark_bar(color=colors()[0], cornerRadiusEnd=4)
        .encode(
            x=alt.X(x, title=x_title or None, sort=sort),
            y=alt.Y(y, title=y_title or None),
            tooltip=list(frame.columns),
        )
    )


def signed_bars(frame: pd.DataFrame, label: str, value: str, *, title: str, value_format=",.0f"):
    """Horizontal bars around zero, blue above and red below."""
    below, above = diverging()
    return (
        alt.Chart(frame)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            y=alt.Y(f"{label}:N", sort=None, title=None, axis=alt.Axis(labelLimit=260)),
            x=alt.X(f"{value}:Q", title=title, axis=alt.Axis(format=value_format)),
            color=alt.condition(alt.datum[value] < 0, alt.value(below), alt.value(above)),
            tooltip=[label, alt.Tooltip(f"{value}:Q", format=value_format)],
        )
    )


def limits(*points: str) -> None:
    with st.expander("What this can't tell you"):
        st.markdown("\n".join(f"- {point}" for point in points))
