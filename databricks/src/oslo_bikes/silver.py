"""Silver: typed, validated and de-duplicated station data."""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from oslo_bikes.config import PipelineConfig

_VEHICLE_TYPE = T.StructType(
    [
        T.StructField("vehicle_type_id", T.StringType()),
        T.StructField("count", T.IntegerType()),
    ]
)

_STATUS_STATION = T.StructType(
    [
        T.StructField("station_id", T.StringType()),
        T.StructField("num_bikes_available", T.IntegerType()),
        T.StructField("num_docks_available", T.IntegerType()),
        T.StructField("vehicle_types_available", T.ArrayType(_VEHICLE_TYPE)),
        T.StructField("is_installed", T.BooleanType()),
        T.StructField("is_renting", T.BooleanType()),
        T.StructField("is_returning", T.BooleanType()),
        T.StructField("last_reported", T.LongType()),
    ]
)

_INFORMATION_STATION = T.StructType(
    [
        T.StructField("station_id", T.StringType()),
        T.StructField("name", T.StringType()),
        T.StructField("lat", T.DoubleType()),
        T.StructField("lon", T.DoubleType()),
        T.StructField("address", T.StringType()),
        T.StructField("cross_street", T.StringType()),
        T.StructField("capacity", T.IntegerType()),
        T.StructField("is_virtual_station", T.BooleanType()),
    ]
)


def envelope_schema(station: T.StructType) -> T.StructType:
    return T.StructType(
        [
            T.StructField("last_updated", T.LongType()),
            T.StructField("ttl", T.IntegerType()),
            T.StructField("version", T.StringType()),
            T.StructField("data", T.StructType([T.StructField("stations", T.ArrayType(station))])),
        ]
    )


STATUS_SCHEMA = envelope_schema(_STATUS_STATION)
INFORMATION_SCHEMA = envelope_schema(_INFORMATION_STATION)

STATUS_REQUIRED = (
    "station_id",
    "reported_at",
    "num_bikes_available",
    "num_docks_available",
    "is_installed",
    "is_renting",
    "is_returning",
)
INFORMATION_REQUIRED = ("station_id", "station_name", "lat", "lon")


def _explode_stations(bronze: DataFrame, schema: T.StructType) -> DataFrame:
    return (
        bronze.withColumn("parsed", F.from_json("raw_payload", schema))
        .select(
            F.timestamp_seconds("parsed.last_updated").alias("feed_updated_at"),
            F.explode("parsed.data.stations").alias("s"),
            "ingested_at",
            "source_file",
        )
    )


def _all_present(columns: tuple[str, ...]):
    condition = F.lit(True)
    for name in columns:
        condition = condition & F.col(name).isNotNull()
    return condition


def status_records(bronze: DataFrame) -> DataFrame:
    """One row per station per payload, before validation."""
    ebikes = F.expr(
        "aggregate(filter(s.vehicle_types_available, v -> v.vehicle_type_id like '%ebike'),"
        " 0, (acc, v) -> acc + coalesce(v.`count`, 0))"
    )
    return _explode_stations(bronze, STATUS_SCHEMA).select(
        F.col("s.station_id").alias("station_id"),
        F.timestamp_seconds("s.last_reported").alias("reported_at"),
        F.col("s.num_bikes_available").alias("num_bikes_available"),
        F.col("s.num_docks_available").alias("num_docks_available"),
        F.coalesce(ebikes, F.lit(0)).alias("num_ebikes_available"),
        F.col("s.is_installed").alias("is_installed"),
        F.col("s.is_renting").alias("is_renting"),
        F.col("s.is_returning").alias("is_returning"),
        "feed_updated_at",
        "ingested_at",
        "source_file",
    )


def clean_status(bronze: DataFrame) -> DataFrame:
    """Valid rows only, one per (station_id, reported_at): the first one ingested."""
    first_seen = Window.partitionBy("station_id", "reported_at").orderBy("ingested_at", "source_file")
    return (
        status_records(bronze)
        .where(_all_present(STATUS_REQUIRED))
        .withColumn("_rank", F.row_number().over(first_seen))
        .where("_rank = 1")
        .drop("_rank", "source_file")
        .withColumn("report_date", F.to_date("reported_at"))
    )


def information_records(bronze: DataFrame) -> DataFrame:
    return _explode_stations(bronze, INFORMATION_SCHEMA).select(
        F.col("s.station_id").alias("station_id"),
        F.col("s.name").alias("station_name"),
        F.col("s.lat").alias("lat"),
        F.col("s.lon").alias("lon"),
        F.col("s.address").alias("address"),
        F.col("s.cross_street").alias("cross_street"),
        F.col("s.capacity").alias("capacity"),
        F.col("s.is_virtual_station").alias("is_virtual_station"),
        "feed_updated_at",
        "ingested_at",
        "source_file",
    )


def clean_stations(bronze: DataFrame) -> DataFrame:
    """Latest valid metadata per station."""
    latest = Window.partitionBy("station_id").orderBy(
        F.col("feed_updated_at").desc(), F.col("ingested_at").desc()
    )
    return (
        information_records(bronze)
        .where(_all_present(INFORMATION_REQUIRED))
        .withColumn("_rank", F.row_number().over(latest))
        .where("_rank = 1")
        .drop("_rank", "source_file")
    )


def rejected(bronze: DataFrame, feed: str) -> DataFrame:
    """Payloads that did not parse, and station records missing a required field."""
    if feed == "station_status":
        schema, records, required = STATUS_SCHEMA, status_records, STATUS_REQUIRED
    else:
        schema, records, required = INFORMATION_SCHEMA, information_records, INFORMATION_REQUIRED

    unparsed = bronze.where(F.from_json("raw_payload", schema)["data"]["stations"].isNull()).select(
        F.lit(feed).alias("feed"),
        F.lit("unparseable_payload").alias("reason"),
        "source_file",
        "ingested_at",
    )
    incomplete = (
        records(bronze)
        .where(~_all_present(required))
        .select(
            F.lit(feed).alias("feed"),
            F.lit("missing_required_field").alias("reason"),
            "source_file",
            "ingested_at",
        )
    )
    return unparsed.unionByName(incomplete)


def merge_status(spark: SparkSession, updates: DataFrame, table: str) -> None:
    """Insert-only MERGE, so replaying a batch adds nothing.

    Insert-only also keeps the table readable as a stream by the Snowflake loader.
    """
    from delta.tables import DeltaTable

    updates.limit(0).write.format("delta").mode("ignore").partitionBy("report_date").saveAsTable(table)
    (
        DeltaTable.forName(spark, table)
        .alias("t")
        .merge(
            updates.alias("s"),
            "t.report_date = s.report_date AND t.station_id = s.station_id"
            " AND t.reported_at = s.reported_at",
        )
        .whenNotMatchedInsertAll()
        .execute()
    )


def merge_stations(spark: SparkSession, updates: DataFrame, table: str) -> None:
    """Upsert the station dimension, never replacing newer metadata with older."""
    from delta.tables import DeltaTable

    updates.limit(0).write.format("delta").mode("ignore").saveAsTable(table)
    (
        DeltaTable.forName(spark, table)
        .alias("t")
        .merge(updates.alias("s"), "t.station_id = s.station_id")
        .whenMatchedUpdateAll(condition="s.feed_updated_at > t.feed_updated_at")
        .whenNotMatchedInsertAll()
        .execute()
    )


def run_silver(spark: SparkSession, config: PipelineConfig) -> None:
    """Process bronze rows added since the last run."""
    steps = {
        "station_status": (clean_status, merge_status, config.silver_status),
        "station_information": (clean_stations, merge_stations, config.silver_stations),
    }
    for feed, (clean, merge, target) in steps.items():

        def process(batch, _batch_id, feed=feed, clean=clean, merge=merge, target=target):
            merge(batch.sparkSession, clean(batch), target)
            rejected(batch, feed).write.format("delta").mode("append").saveAsTable(config.silver_rejects)

        (
            spark.readStream.table(config.bronze_table(feed))
            .writeStream.foreachBatch(process)
            .option("checkpointLocation", config.checkpoint(f"silver_{feed}"))
            .trigger(availableNow=True)
            .start()
            .awaitTermination()
        )
