# Databricks notebook source
# MAGIC %md
# MAGIC # Historical trips: bronze, silver, Snowflake
# MAGIC Run by hand after uploading the CSV files to the `landing/trips` folder of the volume.
# MAGIC Set the `load_snowflake` widget to `false` to stop after silver.

# COMMAND ----------

# MAGIC %run ./_setup

# COMMAND ----------

dbutils.widgets.text("load_snowflake", "true")
dbutils.widgets.text("secret_scope", "oslo_bikes")
dbutils.widgets.text("source_format", "snowflake")

# COMMAND ----------

from oslo_bikes import snowflake_load, trips

trips.run_bronze_trips(spark, config)
trips.run_silver_trips(spark, config)

for table in (config.bronze_table("trips"), config.silver_trips, config.silver_rejects):
    print(f"{table}: {spark.read.table(table).count()} rows")

# COMMAND ----------

if dbutils.widgets.get("load_snowflake") == "true":
    scope = dbutils.widgets.get("secret_scope")
    options = snowflake_load.connector_options(
        lambda name: dbutils.secrets.get(scope=scope, key=name.lower())
    )
    snowflake_load.run_load_trips(spark, config, options, dbutils.widgets.get("source_format"))
    print("Load finished")
