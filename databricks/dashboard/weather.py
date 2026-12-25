"""Daily Oslo weather from Open-Meteo (https://open-meteo.com), data licensed CC BY 4.0."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import requests

URL = "https://archive-api.open-meteo.com/v1/archive"
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)."
OSLO = {"latitude": 59.91, "longitude": 10.75}


def parse(payload: dict) -> pd.DataFrame:
    daily = payload["daily"]
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(daily["time"]),
            "temperature": daily["temperature_2m_mean"],
            "precipitation": daily["precipitation_sum"],
            "wind": daily["wind_speed_10m_max"],
        }
    )
    # The archive lags a few days; days without values are left out.
    return frame.dropna()


def fetch(start: date, end: date, get=requests.get) -> pd.DataFrame:
    params = {
        **OSLO,
        "start_date": start.isoformat(),
        "end_date": min(end, date.today() - timedelta(days=1)).isoformat(),
        "daily": "temperature_2m_mean,precipitation_sum,wind_speed_10m_max",
        "wind_speed_unit": "ms",
        "timezone": "Europe/Oslo",
    }
    response = get(URL, params=params, timeout=60)
    response.raise_for_status()
    return parse(response.json())
