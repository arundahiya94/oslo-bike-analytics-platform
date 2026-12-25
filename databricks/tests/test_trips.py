import csv
import io
from datetime import datetime

from conftest import fixture_csv

from oslo_bikes import trips

INGESTED = datetime(2026, 12, 25, 12, 0)


def rows():
    return list(csv.DictReader(io.StringIO(fixture_csv())))


def bronze_trips(spark, records):
    schema = f"{trips.CSV_SCHEMA}, source_file string, ingested_at timestamp"
    return spark.createDataFrame(
        [(*(record[c] for c in trips.CSV_COLUMNS), "sample.csv", INGESTED) for record in records], schema
    )


def test_fixture_header_matches_the_expected_columns():
    assert tuple(rows()[0]) == trips.CSV_COLUMNS


def test_trips_are_typed(spark):
    clean = trips.clean_trips(bronze_trips(spark, rows())).collect()

    assert len(clean) == 3
    assert {row["duration_seconds"] for row in clean} == {int(r["duration"]) for r in rows()}
    assert all(row["ended_at"] >= row["started_at"] for row in clean)


def test_a_file_loaded_twice_keeps_one_copy(spark):
    assert trips.clean_trips(bronze_trips(spark, rows() + rows())).count() == 3


def test_bad_rows_are_rejected(spark):
    good = rows()[0]
    bad = [
        {**good, "started_at": "yesterday"},
        {**good, "start_station_id": None},
        {**good, "ended_at": "2020-01-01 00:00:00+00:00"},
    ]
    frame = bronze_trips(spark, [good, *bad])

    assert trips.clean_trips(frame).count() == 1
    assert trips.rejected_trips(frame).count() == 3
