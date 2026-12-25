# Databricks notebook source
# MAGIC %md
# MAGIC # Connectivity probe
# MAGIC Run this first. Free Edition limits outbound internet to unlisted "trusted domains".
# MAGIC Any HTTP status code means the host is reachable; a connection or DNS error means it is not.
# MAGIC No Snowflake account is needed: replace `snowflake_host` with your own host once you have one.

# COMMAND ----------

dbutils.widgets.text("snowflake_host", "xy12345.eu-central-1.snowflakecomputing.com")

# COMMAND ----------

from datetime import datetime, timezone

import requests

targets = {
    "entur_gbfs": "https://api.entur.io/mobility/v2/gbfs/v2/oslobysykkel/station_status",
    "snowflake": f"https://{dbutils.widgets.get('snowflake_host')}/",
}

print(f"Probe run at {datetime.now(timezone.utc).isoformat()}")
for name, url in targets.items():
    try:
        response = requests.get(url, headers={"ET-Client-Name": "portfolio-oslobikeanalytics"}, timeout=20)
        print(f"{name}: REACHABLE (HTTP {response.status_code}, {len(response.content)} bytes)")
    except requests.RequestException as exc:
        print(f"{name}: NOT REACHABLE ({type(exc).__name__}: {exc})")
