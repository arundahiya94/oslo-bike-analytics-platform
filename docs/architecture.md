# Architecture

The overview diagrams are in the [root README](../README.md#architecture). This page shows the Databricks version
in more detail.

```mermaid
flowchart TB
    E[Entur GBFS v2]
    CSV[Trip CSV files]
    subgraph DB[Databricks Free Edition, Unity Catalog]
        L[(landing volume)]
        BR[(bronze Delta tables)]
        SI[(silver Delta tables)]
    end
    subgraph SF[Snowflake]
        RAW[(RAW)] -->|dbt, run locally| STG[STAGING views] --> CORE[CORE] --> MARTS[MARTS]
    end

    E -->|01_ingest_bronze polls, every job run| L
    E -.->|only if Databricks cannot reach Entur:<br>poll_and_upload.py on your machine| L
    CSV -->|uploaded by hand| L
    L -->|01_ingest_bronze, or 04_load_trips| BR
    BR -->|02_silver, or 04_load_trips| SI
    SI -->|03_load_snowflake, or 04_load_trips| RAW

    MARTS --> SNAP[(Parquet snapshot)]
    MARTS --> APP[Streamlit dashboard]
    CSV -->|build_insights.py| SUM[(summary tables)] --> APP
    SNAP --> APP
    E -->|live map only, not stored| APP
```

The hourly job runs `01_ingest_bronze`, `02_silver` and `03_load_snowflake` in that order. `04_load_trips` is run by
hand. Each streaming step records its progress in the `checkpoints` volume, so a rerun picks up only new data.

The live map reads Entur directly so that it shows the current state. That read is separate from the pipeline's
own polling, which is what gets stored.

## Decisions

| Decision | Reason |
|---|---|
| Poll to files, then stream the files | GBFS is an HTTP API, not a streaming source. Files give a replayable input with checkpoints |
| Raw payload as one string in bronze | A schema change upstream cannot lose data |
| Insert-only MERGE for silver status | Replays add nothing, and the table stays readable as a stream |
| `foreachBatch` append to Snowflake | The checkpoint tracks what has been sent; dbt removes any repeats |
| dbt outside the Databricks job | Keeps warehouse credentials for modelling away from the workspace and saves compute quota |
