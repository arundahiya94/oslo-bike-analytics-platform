"""End-to-end over local Delta tables: landing files -> bronze -> silver.

Skipped on Windows without HADOOP_HOME; runs on Linux in CI.
"""

import uuid

import pytest
from conftest import CAN_USE_FILES, fixture_text

from oslo_bikes import bronze, gbfs, silver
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
