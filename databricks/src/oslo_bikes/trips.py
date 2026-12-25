"""Historical trip files: bronze (as received) and silver (typed, de-duplicated).

The files are Oslo City Bike trip exports, one row per ride. They describe demand;
they do not say how many bikes a station held.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from oslo_bikes.bronze import apply_trigger
from oslo_bikes.config import PipelineConfig

# Header of the source files, in order.
CSV_COLUMNS = (
    "started_at",
    "ended_at",
    "duration",
    "start_station_id",
    "start_station_name",
    "start_station_description",
    "start_station_latitude",
    "start_station_longitude",
    "end_station_id",
    "end_station_name",
    "end_station_description",
    "end_station_latitude",
    "end_station_longitude",
)
CSV_SCHEMA = ", ".join(f"{name} string" for name in CSV_COLUMNS)

_IDENTITY = ("started_at", "ended_at", "start_station_id", "end_station_id")


def to_bronze_trips(files: DataFrame) -> DataFrame:
    """Keep every column as text and record where and when it arrived."""
    return files.select(*CSV_COLUMNS, "source_file", F.current_timestamp().alias("ingested_at")).withColumn(
        "ingest_date", F.to_date("ingested_at")
    )


def trip_records(bronze: DataFrame) -> DataFrame:
    """One typed row per source row, before validation. Unreadable values become null."""
    return bronze.select(
        F.expr("try_cast(started_at as timestamp)").alias("started_at"),
        F.expr("try_cast(ended_at as timestamp)").alias("ended_at"),
        F.expr("try_cast(duration as int)").alias("duration_seconds"),
        "start_station_id",
        "start_station_name",
        "end_station_id",
        "end_station_name",
        "ingested_at",
        "source_file",
    )


def _valid():
    condition = F.col("ended_at") >= F.col("started_at")
    for name in _IDENTITY:
        condition = condition & F.col(name).isNotNull()
    return F.coalesce(condition, F.lit(False))


def clean_trips(bronze: DataFrame) -> DataFrame:
    """Valid trips, one per (start, end, start station, end station)."""
    key = F.sha2(F.concat_ws("|", *(F.col(name).cast("string") for name in _IDENTITY)), 256)
    return (
        trip_records(bronze)
        .where(_valid())
        .withColumn("trip_key", key)
        .dropDuplicates(["trip_key"])
        .drop("source_file")
        .withColumn("start_date", F.to_date("started_at"))
    )


def rejected_trips(bronze: DataFrame) -> DataFrame:
    return (
        trip_records(bronze)
        .where(~_valid())
        .select(
            F.lit("trips").alias("feed"),
            F.lit("invalid_trip").alias("reason"),
            "source_file",
            "ingested_at",
        )
    )


def merge_trips(spark: SparkSession, updates: DataFrame, table: str) -> None:
    """Insert-only MERGE, so loading a file twice adds nothing."""
    from delta.tables import DeltaTable

    updates.limit(0).write.format("delta").mode("ignore").partitionBy("start_date").saveAsTable(table)
    (
        DeltaTable.forName(spark, table)
        .alias("t")
        .merge(updates.alias("s"), "t.start_date = s.start_date AND t.trip_key = s.trip_key")
        .whenNotMatchedInsertAll()
        .execute()
    )


def run_bronze_trips(spark: SparkSession, config: PipelineConfig) -> None:
    """Append trip files not seen before. A changed file must be uploaded under a new name."""
    files = (
        spark.readStream.format("csv")
        .schema(CSV_SCHEMA)
        .option("header", "true")
        .option("enforceSchema", "false")  # fail if a header does not match
        .load(config.landing("trips"))
        .select("*", F.col("_metadata.file_path").alias("source_file"))
    )
    writer = (
        to_bronze_trips(files)
        .writeStream.format("delta")
        .outputMode("append")
        .partitionBy("ingest_date")
        .option("checkpointLocation", config.checkpoint("bronze_trips"))
    )
    apply_trigger(writer).toTable(config.bronze_table("trips")).awaitTermination()


def run_silver_trips(spark: SparkSession, config: PipelineConfig) -> None:
    target, rejects = config.silver_trips, config.silver_rejects

    def process(batch, _batch_id):
        merge_trips(batch.sparkSession, clean_trips(batch), target)
        rejected_trips(batch).write.format("delta").mode("append").saveAsTable(rejects)

    (
        spark.readStream.table(config.bronze_table("trips"))
        .writeStream.foreachBatch(process)
        .option("checkpointLocation", config.checkpoint("silver_trips"))
        .trigger(availableNow=True)
        .start()
        .awaitTermination()
    )
