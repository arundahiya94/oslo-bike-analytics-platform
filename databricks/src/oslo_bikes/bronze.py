"""Bronze: raw payloads exactly as received, partitioned by ingestion date."""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from oslo_bikes.config import PipelineConfig


def to_bronze(files: DataFrame, feed: str) -> DataFrame:
    """Turn (value, source_file) rows into the bronze schema."""
    return files.select(
        F.lit(feed).alias("feed"),
        F.col("value").alias("raw_payload"),
        F.col("source_file"),
        F.current_timestamp().alias("ingested_at"),
    ).withColumn("ingest_date", F.to_date("ingested_at"))


def apply_trigger(writer, processing_time: str | None = None):
    """Use `AvailableNow` unless a processing-time interval is given.

    A processing-time (always-on) trigger is rejected by serverless compute, so it
    cannot run on Databricks Free Edition. It is kept for classic clusters and
    has not been verified on one.
    """
    if processing_time:
        return writer.trigger(processingTime=processing_time)
    return writer.trigger(availableNow=True)


def run_bronze(
    spark: SparkSession,
    config: PipelineConfig,
    feed: str,
    *,
    processing_time: str | None = None,
):
    """Append new landing files of one feed to its bronze table."""
    files = (
        spark.readStream.format("text")
        .option("wholetext", "true")
        .option("recursiveFileLookup", "true")
        .load(config.landing(feed))
        .select("value", F.col("_metadata.file_path").alias("source_file"))
    )
    writer = (
        to_bronze(files, feed)
        .writeStream.format("delta")
        .outputMode("append")
        .partitionBy("ingest_date")
        .option("checkpointLocation", config.checkpoint(f"bronze_{feed}"))
    )
    query = apply_trigger(writer, processing_time).toTable(config.bronze_table(feed))
    query.awaitTermination()
    return query
