import os
import sys
from datetime import datetime
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

# Spark reads and writes files through Hadoop, which needs native binaries on Windows.
CAN_USE_FILES = os.name != "nt" or bool(os.getenv("HADOOP_HOME"))

os.environ.setdefault("PYSPARK_PYTHON", sys.executable)


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    from pyspark.sql import SparkSession

    builder = (
        SparkSession.builder.master("local[2]")
        .appName("oslo-bikes-tests")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.sql.session.timeZone", "UTC")
    )
    if CAN_USE_FILES:
        from delta import configure_spark_with_delta_pip

        builder = configure_spark_with_delta_pip(
            builder.config("spark.sql.warehouse.dir", str(tmp_path_factory.mktemp("warehouse")))
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        )
    session = builder.getOrCreate()
    yield session
    session.stop()


def fixture_text(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


def fixture_csv() -> str:
    return (FIXTURES / "trips.csv").read_text(encoding="utf-8")


@pytest.fixture
def bronze(spark):
    """Build a bronze-shaped DataFrame from (payload, ingested_at, source_file) tuples."""

    def build(*rows):
        schema = "raw_payload string, ingested_at timestamp, source_file string"
        return spark.createDataFrame(
            [(payload, datetime.fromisoformat(ingested), name) for payload, ingested, name in rows], schema
        )

    return build
