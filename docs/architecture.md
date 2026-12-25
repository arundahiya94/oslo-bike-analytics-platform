# Architecture

The overview diagrams are in the [root README](../README.md#architecture). This page shows the Databricks version
in more detail.

```mermaid
flowchart TB
    E[Entur GBFS v2]
    subgraph DB[Databricks Free Edition job, hourly]
        direction LR
        T1[01_ingest_bronze] --> T2[02_silver] --> T3[03_load_snowflake]
    end
    subgraph UC[Unity Catalog]
        L[(landing volume)]
        BR[(bronze)]
        SI[(silver)]
        CK[(checkpoints volume)]
    end
    subgraph SF[Snowflake]
        RAW[(RAW)] --> STG[STAGING views] --> CORE[CORE] --> MARTS[MARTS]
    end
    E --> T1
    E -.->|fallback: poll_and_upload.py| L
    T1 --> L --> BR
    T2 --> SI
    T3 --> RAW
    DBT[dbt, run locally] --> STG
    MARTS --> SNAP[(Parquet snapshot)]
    MARTS --> APP[Streamlit]
    SNAP --> APP
    E --> APP
```

## Decisions

| Decision | Reason |
|---|---|
| Poll to files, then stream the files | GBFS is an HTTP API, not a streaming source. Files give a replayable input with checkpoints |
| Raw payload as one string in bronze | A schema change upstream cannot lose data |
| Insert-only MERGE for silver status | Replays add nothing, and the table stays readable as a stream |
| `foreachBatch` append to Snowflake | The checkpoint tracks what has been sent; dbt removes any repeats |
| dbt outside the Databricks job | Keeps warehouse credentials for modelling away from the workspace and saves compute quota |
