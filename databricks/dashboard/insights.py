"""Pure calculations behind the dashboard. No Streamlit and no file access.

The validity rules mirror `oslo_bikes.trips` (the Spark pipeline); a test keeps them in step.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from calendar_no import holidays

TZ = "Europe/Oslo"
IDENTITY = ["started_at", "ended_at", "start_station_id", "end_station_id"]
SEASONS = ("Winter", "Spring", "Summer", "Autumn")
SEASON_OF_MONTH = {m: SEASONS[(m % 12) // 3] for m in range(1, 13)}
STATION_HOUR_KEYS = ["year", "season", "day_type", "station_id", "hour"]


def day_type(dates: pd.Series) -> pd.Series:
    """'Weekday' or 'Weekend' by the calendar; public holidays count as 'Weekend'."""
    dates = pd.to_datetime(dates)
    off = set()
    for year in dates.dt.year.unique():
        off |= set(holidays(int(year)))
    weekend = (dates.dt.day_of_week >= 5) | dates.dt.date.isin(off)
    return pd.Series(np.where(weekend, "Weekend", "Weekday"), index=dates.index)


def prepare_trips(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Valid, de-duplicated trips with Oslo-time fields, plus what was dropped."""
    started = pd.to_datetime(raw["started_at"], utc=True, format="ISO8601", errors="coerce")
    ended = pd.to_datetime(raw["ended_at"], utc=True, format="ISO8601", errors="coerce")
    valid = (ended >= started) & raw["start_station_id"].notna() & raw["end_station_id"].notna()
    duplicate = raw[valid].duplicated(IDENTITY)
    keep = duplicate.index[~duplicate]

    trips = raw.loc[keep].copy()
    local_start = started.loc[keep].dt.tz_convert(TZ).dt.tz_localize(None)
    local_end = ended.loc[keep].dt.tz_convert(TZ).dt.tz_localize(None)
    trips["date"] = local_start.dt.normalize()
    trips["hour"] = local_start.dt.hour
    trips["end_date"] = local_end.dt.normalize()
    trips["end_hour"] = local_end.dt.hour
    trips["minutes"] = (ended.loc[keep] - started.loc[keep]).dt.total_seconds() / 60
    coordinates = [
        pd.to_numeric(trips[f"{side}_station_{axis}"], errors="coerce")
        for side in ("start", "end")
        for axis in ("latitude", "longitude")
    ]
    trips["km"] = straight_km(*coordinates)
    stats = {
        "rows": len(raw),
        "rejected": int((~valid).sum()),
        "duplicates": int(duplicate.sum()),
    }
    return trips, stats


def straight_km(lat1, lon1, lat2, lon2):
    """Great-circle distance; the ridden route is longer."""
    lat1, lon1, lat2, lon2 = (np.radians(value) for value in (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(a))


def _calendar_keys(frame: pd.DataFrame, date_column: str) -> pd.DataFrame:
    dates = frame[date_column]
    unique = pd.Series(dates.unique())
    types = dict(zip(unique, day_type(unique), strict=True))
    return frame.assign(
        year=dates.dt.year,
        season=dates.dt.month.map(SEASON_OF_MONTH),
        day_type=dates.map(types),
    )


def aggregate_trips(trips: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Small tables that can be added up across files with `combine`."""
    departures = _calendar_keys(trips, "date").rename(columns={"start_station_id": "station_id"})
    arrivals = _calendar_keys(trips.drop(columns="hour"), "end_date").rename(
        columns={"end_station_id": "station_id", "end_hour": "hour"}
    )
    station_hour = pd.concat(
        [
            departures.groupby(STATION_HOUR_KEYS).size().rename("departures"),
            arrivals.groupby(STATION_HOUR_KEYS).size().rename("arrivals"),
        ],
        axis=1,
    )
    station_hour = station_hour.fillna(0).astype(int).reset_index()

    year = trips["date"].dt.year
    routes = trips.assign(year=year).groupby(["year", "start_station_id", "end_station_id"]).size()
    histogram = pd.concat(
        [
            pd.DataFrame(
                {"year": year, "measure": "minutes", "bucket": trips["minutes"].clip(upper=61) // 1}
            ),
            pd.DataFrame({"year": year, "measure": "km", "bucket": (trips["km"].clip(upper=8) * 4) // 1 / 4}),
        ]
    )
    stations = pd.concat(
        [
            trips[
                [f"{side}_station_{c}" for c in ("id", "name", "latitude", "longitude")] + ["date"]
            ].set_axis(["station_id", "name", "lat", "lon", "seen"], axis=1)
            for side in ("start", "end")
        ]
    )
    return {
        "daily": trips.groupby("date").size().rename("trips").reset_index(),
        "station_day": trips.groupby(["date", "start_station_id"])
        .size()
        .rename("trips")
        .reset_index()
        .rename(columns={"start_station_id": "station_id"}),
        "hourly": trips.groupby(["date", "hour"]).size().rename("trips").reset_index(),
        "station_hour": station_hour,
        "routes": routes.rename("trips").reset_index(),
        "histogram": histogram.groupby(["year", "measure", "bucket"]).size().rename("trips").reset_index(),
        "stations": stations.sort_values("seen").drop_duplicates("station_id", keep="last"),
    }


_SUM_KEYS = {
    "daily": ["date"],
    "station_day": ["date", "station_id"],
    "hourly": ["date", "hour"],
    "station_hour": STATION_HOUR_KEYS,
    "routes": ["year", "start_station_id", "end_station_id"],
    "histogram": ["year", "measure", "bucket"],
}


def combine(parts: list[dict[str, pd.DataFrame]], top_routes: int = 300) -> dict[str, pd.DataFrame]:
    """Add per-file tables together. Only the busiest routes of each year are kept."""
    tables = {
        name: pd.concat([p[name] for p in parts]).groupby(keys, as_index=False).sum()
        for name, keys in _SUM_KEYS.items()
    }
    stations = pd.concat([p["stations"] for p in parts]).sort_values("seen")
    stations = stations.drop_duplicates("station_id", keep="last").drop(columns="seen")
    stations[["lat", "lon"]] = stations[["lat", "lon"]].apply(pd.to_numeric)
    tables["stations"] = stations.reset_index(drop=True)
    routes = tables["routes"].sort_values("trips", ascending=False)
    tables["routes"] = routes.groupby("year").head(top_routes).reset_index(drop=True)
    return tables


# --- questions the pages ask ------------------------------------------------------------


def year_over_year(daily: pd.DataFrame) -> pd.DataFrame:
    """Trips per year up to the same calendar day as the newest data, so years compare fairly."""
    last = daily["date"].max()
    cutoff = (last.month, last.day)
    until = [(d.month, d.day) <= cutoff for d in daily["date"]]
    totals = daily[until].groupby(daily["date"].dt.year)["trips"].sum()
    result = totals.rename_axis("year").reset_index()
    result["change"] = result["trips"].pct_change()
    return result


def stations_in_every_year(station_day: pd.DataFrame) -> set:
    years = station_day.groupby("station_id")["date"].agg(lambda d: d.dt.year.nunique())
    return set(years[years == station_day["date"].dt.year.nunique()].index)


def complete_days(daily: pd.DataFrame, hourly: pd.DataFrame) -> pd.DataFrame:
    """Drop the newest day if its trips stop before 23:00: it was exported part-way through."""
    last = daily["date"].max()
    if len(daily) > 1 and hourly.loc[hourly["date"] == last, "hour"].max() < 23:
        return daily[daily["date"] != last]
    return daily


def median_bucket(histogram: pd.DataFrame) -> float:
    ordered = histogram.groupby("bucket")["trips"].sum().sort_index()
    return float(ordered.index[ordered.cumsum().searchsorted(ordered.sum() / 2)])


def typical_day(station_hour: pd.DataFrame, daily: pd.DataFrame, years, seasons, kind: str) -> pd.DataFrame:
    """Average departures and arrivals per station and hour on one day of the chosen kind."""
    days = daily[daily["date"].dt.year.isin(years)]
    days = days[days["date"].dt.month.map(SEASON_OF_MONTH).isin(seasons)]
    number_of_days = int((day_type(days["date"]) == kind).sum()) if len(days) else 0
    chosen = station_hour[
        station_hour["year"].isin(years)
        & station_hour["season"].isin(seasons)
        & (station_hour["day_type"] == kind)
    ]
    result = chosen.groupby(["station_id", "hour"], as_index=False)[["departures", "arrivals"]].sum()
    if number_of_days:
        result[["departures", "arrivals"]] = result[["departures", "arrivals"]] / number_of_days
    return result


def bikes_needed(profile: pd.DataFrame, first_hour: int = 5) -> pd.DataFrame:
    """Bikes a station must hold at `first_hour` to get through a typical day without restocking.

    It is the deepest point of the running total of arrivals minus departures.
    """
    ordered = profile.assign(order=(profile["hour"] - first_hour) % 24).sort_values(["station_id", "order"])
    running = (ordered["arrivals"] - ordered["departures"]).groupby(ordered["station_id"]).cumsum()
    lowest = running.groupby(ordered["station_id"]).min()
    return (-lowest).clip(lower=0).rename("bikes_needed").reset_index()


def at_risk(live: pd.DataFrame, profile: pd.DataFrame, hour: int, horizon: int = 2) -> pd.DataFrame:
    """Stations whose bikes on hand will not cover the usual net outflow of the next hours.

    `live` needs station_id (numeric part) and num_bikes_available.
    """
    hours = [(hour + step) % 24 for step in range(horizon)]
    window = profile[profile["hour"].isin(hours)]
    flow = window.groupby("station_id")[["departures", "arrivals"]].sum()
    joined = live.join(flow, on="station_id", how="inner")
    joined["net_outflow"] = joined["departures"] - joined["arrivals"]
    joined["expected_bikes"] = joined["num_bikes_available"] - joined["net_outflow"]
    risky = joined[(joined["net_outflow"] > 0) & (joined["expected_bikes"] < 1)]
    return risky.sort_values(["expected_bikes", "departures"], ascending=[True, False])


def against_baseline(daily: pd.DataFrame, window_days: int = 21) -> pd.DataFrame:
    """Each day's trips relative to the median ordinary day of its kind within +-window_days.

    Ordinary days exclude public holidays. This removes most of the season from the comparison.
    """
    days = daily.sort_values("date").reset_index(drop=True)
    off = {}
    for year in days["date"].dt.year.unique():
        off.update(holidays(int(year)))
    days["holiday"] = days["date"].dt.date.map(off)
    days["weekend"] = days["date"].dt.day_of_week >= 5
    baselines = []
    for row in days.itertuples():
        near = days[
            ((days["date"] - row.date).abs() <= pd.Timedelta(days=window_days))
            & (days["date"] != row.date)
            & (days["weekend"] == row.weekend)
            & days["holiday"].isna()
        ]
        baselines.append(near["trips"].median() if len(near) >= 3 else np.nan)
    days["baseline"] = baselines
    days["ratio"] = days["trips"] / days["baseline"]
    return days


def weather_effects(compared: pd.DataFrame, weather: pd.DataFrame) -> pd.DataFrame:
    """Median difference from the baseline for groups of days, holidays excluded."""
    merged = compared.merge(weather, on="date")
    merged = merged[merged["holiday"].isna() & merged["ratio"].notna()].copy()
    # temperature relative to the surrounding weeks, so that summer is not just "warm"
    smooth = merged.set_index("date")["temperature"].rolling("43D", center=True).median()
    merged["temperature_gap"] = merged["temperature"].to_numpy() - smooth.to_numpy()
    groups = {
        "Rain": pd.cut(merged["precipitation"], [-1, 0.5, 5, np.inf], labels=["Dry", "Some rain", "Wet"]),
        "Temperature for the season": pd.cut(
            merged["temperature_gap"], [-np.inf, -3, 3, np.inf], labels=["Colder", "Normal", "Warmer"]
        ),
        "Wind (daily maximum)": pd.cut(
            merged["wind"], [-1, 4, 7, np.inf], labels=["Calm", "Breezy", "Windy"]
        ),
    }
    rows = []
    for factor, labels in groups.items():
        for label, ratios in merged.groupby(labels, observed=True)["ratio"]:
            rows.append((factor, str(label), float(ratios.median() - 1), len(ratios)))
    return pd.DataFrame(rows, columns=["factor", "group", "change", "days"])


def missing_days(dates: pd.Series) -> list:
    """Calendar days without any trip between the first and last day."""
    present = pd.DatetimeIndex(dates.unique())
    return [d.date() for d in pd.date_range(present.min(), present.max()).difference(present)]


def station_snapshots(status_bodies: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Empty and full counts per station, date and hour, and the number of polls per hour."""
    rows = []
    polls = []
    for body in status_bodies:
        moment = pd.Timestamp(body["last_updated"], unit="s", tz="UTC").tz_convert(TZ)
        date, hour = moment.tz_localize(None).normalize(), moment.hour
        polls.append((date, hour))
        for station in body["data"]["stations"]:
            if not (station.get("is_installed", True) and station.get("is_renting", True)):
                continue
            rows.append(
                (
                    station["station_id"].split(":")[-1],
                    date,
                    hour,
                    int(station["num_bikes_available"] == 0),
                    int(station.get("num_docks_available") == 0),
                )
            )
    snapshots = pd.DataFrame(rows, columns=["station_id", "date", "hour", "empty", "full"])
    keys = ["station_id", "date", "hour"]
    reliability = (
        snapshots.assign(snapshots=1).groupby(keys, as_index=False)[["snapshots", "empty", "full"]].sum()
    )
    coverage = pd.DataFrame(polls, columns=["date", "hour"]).value_counts().rename("polls")
    return reliability, coverage.reset_index().sort_values(["date", "hour"])


def enough_coverage(coverage: pd.DataFrame, hours: int = 48, days: int = 2) -> bool:
    return len(coverage) >= hours and coverage["date"].nunique() >= days
