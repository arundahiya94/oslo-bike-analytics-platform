# Databricks notebook source
# Shared by the pipeline notebooks through `%run ./_setup`.
import os
import sys

src_path = os.path.abspath(os.path.join(os.getcwd(), "..", "src"))
if src_path not in sys.path:
    sys.path.insert(0, src_path)

# COMMAND ----------

from pyspark import cloudpickle

import oslo_bikes.bronze
import oslo_bikes.config
import oslo_bikes.silver
import oslo_bikes.snowflake_load
import oslo_bikes.trips

# foreachBatch functions run in a separate Python process that may not see
# `src_path`, so ship these modules with the function instead of by import.
for module in (
    oslo_bikes.bronze,
    oslo_bikes.config,
    oslo_bikes.silver,
    oslo_bikes.snowflake_load,
    oslo_bikes.trips,
):
    cloudpickle.register_pickle_by_value(module)

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "oslo_bikes")

config = oslo_bikes.config.PipelineConfig.for_unity_catalog(
    dbutils.widgets.get("catalog"), dbutils.widgets.get("schema")
)

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {config.schema_name}")
for volume in ("landing", "checkpoints"):
    spark.sql(f"CREATE VOLUME IF NOT EXISTS {config.schema_name}.{volume}")
