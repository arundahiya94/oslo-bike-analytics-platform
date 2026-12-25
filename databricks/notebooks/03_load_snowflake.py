# Databricks notebook source
# MAGIC %md
# MAGIC # Load silver into Snowflake RAW
# MAGIC Settings come from the secret scope (widget `secret_scope`); see `databricks/README.md`.

# COMMAND ----------

# MAGIC %run ./_setup

# COMMAND ----------

dbutils.widgets.text("secret_scope", "oslo_bikes")
dbutils.widgets.text("source_format", "snowflake")

# COMMAND ----------

from oslo_bikes import snowflake_load

scope = dbutils.widgets.get("secret_scope")
options = snowflake_load.connector_options(
    lambda name: dbutils.secrets.get(scope=scope, key=name.lower())
)
snowflake_load.run_load(spark, config, options, dbutils.widgets.get("source_format"))
print("Load finished")
