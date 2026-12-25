"""End-to-end over local Delta tables: landing files -> bronze -> silver.

Skipped on Windows without HADOOP_HOME; runs on Linux in CI.
"""

import uuid

import pytest
from conftest import CAN_USE_FILES, fixture_csv, fixture_text

from oslo_bikes import bronze, gbfs, silver, trips
from oslo_bikes.config import FEEDS, PipelineConfig

pytestmark = pytest.mark.skipif(not CAN_USE_FILES, reason="Spark file I/O needs HADOOP_HOME on Windows")


@pytest.fixture
def config(spark, tmp_path):
    schema = f"test_{uuid.uuid4().hex[:8]}"
    spark.sql(f"CREATE SCHEMA {schema}")
    yield PipelineConfig(schema, str(tmp_path / "landing"), str(tmp_path / "checkpoints"))
    spark.sql(f"DROP SCHEMA {schema} CASCADE")


def run_pipeline(spark, config):
    for feed in FEEDS:
        bronze.run_bronze(spark, config, feed)
    silver.run_silver(spark, config)


def land(config):
    gbfs.poll(gbfs.write_to_directory(config.landing_path), fetch=fixture_text)


def test_reruns_and_replayed_payloads_add_no_duplicates(spark, config):
    land(config)
    run_pipeline(spark, config)
    land(config)  # the same report times arrive again in new files
    run_pipeline(spark, config)
    run_pipeline(spark, config)  # nothing new

    assert spark.table(config.bronze_table("station_status")).count() == 2
    assert spark.table(config.silver_status).count() == 3
    assert spark.table(config.silver_stations).count() == 3
    assert spark.table(config.silver_rejects).count() == 0


def test_the_same_trips_in_a_second_file_add_nothing(spark, config, tmp_path):
    folder = tmp_path / "landing" / "trips"
    folder.mkdir(parents=True)
    for name in ("first.csv", "second.csv"):
        (folder / name).write_text(fixture_csv(), encoding="utf-8")
        trips.run_bronze_trips(spark, config)
        trips.run_silver_trips(spark, config)

    assert spark.table(config.bronze_table("trips")).count() == 6
    assert spark.table(config.silver_trips).count() == 3
