# Databricks notebook source
# MAGIC %md
# MAGIC # Silver: validate, de-duplicate and merge

# COMMAND ----------

# MAGIC %run ./_setup

# COMMAND ----------

from oslo_bikes import silver

silver.run_silver(spark, config)

# COMMAND ----------

for table in (config.silver_status, config.silver_stations, config.silver_rejects):
    print(f"{table}: {spark.read.table(table).count()} rows")
