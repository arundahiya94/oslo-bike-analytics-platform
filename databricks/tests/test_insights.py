from datetime import date

import pandas as pd
from conftest import fixture_csv

import auth
import calendar_no
import insights
from oslo_bikes import trips


def raw_trips():
    import io

    return pd.read_csv(io.StringIO(fixture_csv()), dtype=str)


def test_holidays_follow_easter():
    days = calendar_no.holidays(2026)
    assert calendar_no.easter_sunday(2026) == date(2026, 4, 5)
    assert calendar_no.easter_sunday(2025) == date(2025, 4, 20)
    assert days[date(2026, 5, 17)] == "Constitution Day"
    assert days[date(2026, 4, 3)] == "Good Friday"


def test_prepare_uses_oslo_time_and_reports_what_it_dropped():
    raw = raw_trips()
    bad = raw.iloc[[0]].assign(ended_at="2020-01-01 00:00:00+00:00")
    clean, stats = insights.prepare_trips(pd.concat([raw, raw.iloc[[0]], bad], ignore_index=True))

    assert stats == {"rows": 5, "rejected": 1, "duplicates": 1}
    assert len(clean) == 3
    # 22:00 UTC on 31 August is 00:00 on 1 September in Oslo
    assert set(clean["hour"]) == {0}
    assert clean["date"].min() == pd.Timestamp("2026-09-01")


def test_validity_rule_matches_the_spark_pipeline(spark):
    raw = raw_trips()
    good = raw.iloc[0].to_dict()
    rows = [
        *raw.to_dict("records"),
        good,
        {**good, "started_at": "yesterday"},
        {**good, "start_station_id": None},
        {**good, "ended_at": "2020-01-01 00:00:00+00:00"},
    ]
    clean, _ = insights.prepare_trips(pd.DataFrame(rows))
    schema = f"{trips.CSV_SCHEMA}, source_file string, ingested_at timestamp"
    frame = spark.createDataFrame([(*(r[c] for c in trips.CSV_COLUMNS), "f", None) for r in rows], schema)
    assert len(clean) == trips.clean_trips(frame).count() == 3


def profile(rows):
    return pd.DataFrame(rows, columns=["station_id", "hour", "departures", "arrivals"])


def test_bikes_needed_is_the_deepest_point_of_the_day_from_five():
    flows = profile([("a", 7, 5.0, 0.0), ("a", 16, 0.0, 8.0), ("a", 3, 2.0, 0.0), ("b", 9, 0.0, 4.0)])
    need = insights.bikes_needed(flows).set_index("station_id")["bikes_needed"]
    # 03:00 belongs to the end of the day, after the evening arrivals
    assert need.to_dict() == {"a": 5.0, "b": 0.0}


def test_at_risk_lists_only_stations_expected_to_run_out():
    flows = profile([("a", 8, 3.0, 0.0), ("a", 9, 1.0, 0.0), ("b", 8, 1.0, 0.0)])
    live = pd.DataFrame({"station_id": ["a", "b"], "num_bikes_available": [2, 9]})
    risky = insights.at_risk(live, flows, hour=8)
    assert risky["station_id"].tolist() == ["a"]
    assert risky["expected_bikes"].tolist() == [-2.0]


def test_baseline_compares_with_ordinary_days_of_the_same_kind():
    dates = pd.date_range("2026-09-01", "2026-10-15")
    daily = pd.DataFrame({"date": dates, "trips": [50 if d.dayofweek >= 5 else 100 for d in dates]})
    daily.loc[daily["date"] == "2026-09-15", "trips"] = 150

    ratio = insights.against_baseline(daily).set_index("date")["ratio"]

    assert ratio[pd.Timestamp("2026-09-15")] == 1.5
    assert ratio[pd.Timestamp("2026-09-19")] == 1.0  # a Saturday against Saturdays and Sundays


def test_year_over_year_stops_at_the_newest_calendar_day():
    daily = pd.DataFrame(
        {
            "date": pd.to_datetime(["2025-03-01", "2025-12-01", "2026-03-01", "2026-06-01"]),
            "trips": [10, 99, 12, 3],
        }
    )
    result = insights.year_over_year(daily)
    assert result["trips"].tolist() == [10, 15]
    assert result["change"].iloc[1] == 0.5


def test_partial_last_day_is_left_out():
    daily = pd.DataFrame({"date": pd.to_datetime(["2026-12-24", "2026-12-25"]), "trips": [9, 2]})
    hourly = pd.DataFrame({"date": daily["date"], "hour": [23, 18], "trips": [1, 2]})
    assert insights.complete_days(daily, hourly)["date"].tolist() == [pd.Timestamp("2026-12-24")]


def test_reliability_counts_empty_and_full_readings():
    station = {"station_id": "YOS:Station:1", "num_bikes_available": 0, "num_docks_available": 5}
    closed = {**station, "station_id": "YOS:Station:2", "is_renting": False}
    body = {"last_updated": 1798200000, "data": {"stations": [station, closed]}}

    reliability, coverage = insights.station_snapshots([body, body])

    assert reliability[["station_id", "snapshots", "empty", "full"]].values.tolist() == [["1", 2, 2, 0]]
    assert coverage["polls"].tolist() == [2]
    assert not insights.enough_coverage(coverage)


def test_login_accepts_only_the_right_password(tmp_path, monkeypatch):
    monkeypatch.delenv("DASHBOARD_ADMIN_PASSWORD", raising=False)
    db = tmp_path / "users.db"
    auth.ensure_users(db)

    assert auth.verify("admin", "root", db) == "admin"
    assert auth.verify("viewer", "viewer", db) == "viewer"
    assert auth.verify("admin", "viewer", db) is None
    assert auth.verify("nobody", "root", db) is None
    assert b"root" not in db.read_bytes().replace(b"nobody", b"")


def test_environment_password_replaces_the_demo_one(tmp_path, monkeypatch):
    db = tmp_path / "users.db"
    monkeypatch.delenv("DASHBOARD_ADMIN_PASSWORD", raising=False)
    auth.ensure_users(db)
    monkeypatch.setenv("DASHBOARD_ADMIN_PASSWORD", "something-else")
    auth.ensure_users(db)

    assert auth.verify("admin", "root", db) is None
    assert auth.verify("admin", "something-else", db) == "admin"
    assert "admin" not in auth.demo_hint()
