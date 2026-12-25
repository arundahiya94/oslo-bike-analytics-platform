# Lineage

## End to end

```mermaid
flowchart LR
    A[GBFS station_status] --> B1[bronze_station_status] --> S1[silver_station_status] --> R1[RAW.STATION_STATUS]
    C[GBFS station_information] --> B2[bronze_station_information] --> S2[silver_stations] --> R2[RAW.STATION_INFORMATION]
    B1 --> X[silver_rejects]
    B2 --> X
    R1 --> T1[stg_station_status] --> F[fct_station_availability]
    R2 --> T2[stg_station_information] --> DS[dim_stations]
    F --> DD[dim_date]
    F --> MH[mart_station_hourly]
    F --> MD[mart_station_daily]
    DS --> MD
    MH --> APP[dashboard]
    MD --> APP
    TC --> BI[build_insights.py] --> APP
    LJ[collected snapshots] --> BI
    OM[Open-Meteo] --> BI
    TC[Trip CSV files] --> B3[bronze_trips] --> S3[silver_trips] --> R3[RAW.TRIPS]
    B3 --> X
    R3 --> T3[stg_trips] --> FT[fct_trips] --> MT[mart_station_demand_hourly] --> APP
```

## Tracing a row

- Bronze keeps the landing file path in `source_file`; rejected records keep it too.
- `ingested_at` is set in bronze and `loaded_at` when the row is sent to Snowflake.

## dbt docs

The part from `RAW` onwards is generated from the models:

```bash
cd databricks/dbt
dbt docs generate --profiles-dir .
dbt docs serve --profiles-dir .
```

This needs a Snowflake connection and has not been run yet.
