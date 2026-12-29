# First run on Databricks Free Edition (December 2026)

Cell output copied by hand from the notebooks of a Free Edition workspace on serverless compute. The notebooks were
run manually; the scheduled job was not deployed. Snowflake was not involved.

## 00_connectivity_probe

```
Probe run at 2026-12-26T11:49:33.552906+00:00
entur_gbfs: REACHABLE (HTTP 200, 75903 bytes)
snowflake: REACHABLE (HTTP 404, 14838 bytes)
```

The Snowflake host was the placeholder in the notebook, so this shows only that the domain is reachable.

## 01_ingest_bronze

The first attempt collected and loaded the status readings, then failed while counting new rows
(`TypeError: unsupported operand type(s) for +: 'int' and 'NoneType'`). The notebook now counts the table itself.
Output of the next run:

```
workspace.oslo_bikes.bronze_station_status: 5 new rows, 10 in total
workspace.oslo_bikes.bronze_station_information: 2 new rows, 2 in total
```

One bronze row is one whole feed response.

## 02_silver

```
workspace.oslo_bikes.silver_station_status: 2510 rows
workspace.oslo_bikes.silver_stations: 251 rows
workspace.oslo_bikes.silver_rejects: 0 rows
```

2,510 is 10 status readings x 251 stations.
