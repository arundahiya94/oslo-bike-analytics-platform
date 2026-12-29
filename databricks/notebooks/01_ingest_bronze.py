# Databricks notebook source
# MAGIC %md
# MAGIC # Bronze ingestion
# MAGIC 1. Poll the GBFS feeds into the landing volume (skipped when `polls` is 0, for the fallback uploader).
# MAGIC 2. Append new files to Delta bronze tables with Structured Streaming (`AvailableNow`).

# COMMAND ----------

# MAGIC %run ./_setup

# COMMAND ----------

dbutils.widgets.text("polls", "5")
dbutils.widgets.text("interval_seconds", "60")
dbutils.widgets.text("processing_time", "")  # classic clusters only; not supported on serverless

# COMMAND ----------

from oslo_bikes import bronze, gbfs
from oslo_bikes.config import FEEDS

polls = int(dbutils.widgets.get("polls"))
if polls > 0:
    written = gbfs.poll(
        gbfs.write_to_directory(config.landing_path),
        polls=polls,
        interval_seconds=int(dbutils.widgets.get("interval_seconds")),
    )
    print(f"Wrote {written} files to {config.landing_path}")

# COMMAND ----------

# Count the table itself: stream progress on serverless can report no row count.
def row_count(table):
    return spark.read.table(table).count() if spark.catalog.tableExists(table) else 0


for feed in FEEDS:
    table = config.bronze_table(feed)
    before = row_count(table)
    bronze.run_bronze(spark, config, feed, processing_time=dbutils.widgets.get("processing_time") or None)
    total = row_count(table)
    print(f"{table}: {total - before} new rows, {total} in total")
