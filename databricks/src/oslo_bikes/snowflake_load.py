"""Append new silver rows to Snowflake RAW with the Snowflake Spark Connector.

The column order below must match `snowflake/setup.sql`: the connector maps
appended columns by position. A test enforces this.
"""

from __future__ import annotations

from collections.abc import Callable

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from oslo_bikes.config import PipelineConfig

# On Databricks serverless the bundled connector is addressed as "snowflake".
# With the Maven package elsewhere the name is "net.snowflake.spark.snowflake".
DEFAULT_FORMAT = "snowflake"

STATUS_COLUMNS = (
    "station_id",
    "reported_at",
    "num_bikes_available",
    "num_docks_available",
    "num_ebikes_available",
    "is_installed",
    "is_renting",
    "is_returning",
    "feed_updated_at",
    "ingested_at",
    "loaded_at",
)
STATION_COLUMNS = (
    "station_id",
    "station_name",
    "lat",
    "lon",
    "address",
    "cross_street",
    "capacity",
    "is_virtual_station",
    "feed_updated_at",
    "ingested_at",
    "loaded_at",
)
TRIP_COLUMNS = (
    "trip_key",
    "started_at",
    "ended_at",
    "duration_seconds",
    "start_station_id",
    "start_station_name",
    "end_station_id",
    "end_station_name",
    "ingested_at",
    "loaded_at",
)
STATUS_TABLE = "STATION_STATUS"
STATION_TABLE = "STATION_INFORMATION"
TRIP_TABLE = "TRIPS"

# connector option -> environment variable (the secret key is the same name, lower case)
_OPTION_SOURCES = {
    "host": "SNOWFLAKE_HOST",
    "sfUser": "SNOWFLAKE_LOADER_USER",
    "sfPassword": "SNOWFLAKE_LOADER_PASSWORD",
    "sfDatabase": "SNOWFLAKE_DATABASE",
    "sfSchema": "SNOWFLAKE_RAW_SCHEMA",
    "sfWarehouse": "SNOWFLAKE_WAREHOUSE",
}


def connector_options(get: Callable[[str], str | None]) -> dict[str, str]:
    """Build connector options from a lookup such as `os.environ.get`.

    Only options documented as supported on serverless are set. The role comes
    from the loader user's DEFAULT_ROLE.
    """
    options = {option: get(name) for option, name in _OPTION_SOURCES.items()}
    missing = [_OPTION_SOURCES[option] for option, value in options.items() if not value]
    if missing:
        raise KeyError(f"Missing Snowflake settings: {', '.join(missing)}")
    return options


def prepare(df: DataFrame, columns: tuple[str, ...]) -> DataFrame:
    return df.withColumn("loaded_at", F.current_timestamp()).select(*columns)


def write_to_snowflake(df: DataFrame, table: str, options: dict[str, str], source_format: str) -> None:
    df.write.format(source_format).options(**options).option("dbtable", table).mode("append").save()


def run_load(
    spark: SparkSession,
    config: PipelineConfig,
    options: dict[str, str],
    source_format: str = DEFAULT_FORMAT,
) -> None:
    """Load status rows not yet sent, then a snapshot of the station dimension.

    Delivery is at least once: a retried batch can be written twice. The dbt
    staging models de-duplicate.
    """

    def load_status(batch, _batch_id):
        write_to_snowflake(prepare(batch, STATUS_COLUMNS), STATUS_TABLE, options, source_format)

    (
        spark.readStream.table(config.silver_status)
        .writeStream.foreachBatch(load_status)
        .option("checkpointLocation", config.checkpoint("snowflake_station_status"))
        .trigger(availableNow=True)
        .start()
        .awaitTermination()
    )
    stations = prepare(spark.read.table(config.silver_stations), STATION_COLUMNS)
    write_to_snowflake(stations, STATION_TABLE, options, source_format)


def run_load_trips(
    spark: SparkSession,
    config: PipelineConfig,
    options: dict[str, str],
    source_format: str = DEFAULT_FORMAT,
) -> None:
    """Load silver trips not yet sent. At least once, like the status load."""

    def load(batch, _batch_id):
        write_to_snowflake(prepare(batch, TRIP_COLUMNS), TRIP_TABLE, options, source_format)

    (
        spark.readStream.table(config.silver_trips)
        .writeStream.foreachBatch(load)
        .option("checkpointLocation", config.checkpoint("snowflake_trips"))
        .trigger(availableNow=True)
        .start()
        .awaitTermination()
    )
