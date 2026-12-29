# Oslo bike-share analytics platform

How available are Oslo's city bikes, station by station, over the day? This repository answers that from the
live [GBFS feeds](https://gbfs.org/) that Oslo Bysykkel publishes through Entur, and implements the pipeline twice:

| Folder | Stack |
|---|---|
| [gcp/](gcp/README.md) | Pub/Sub, Dataproc, BigQuery, dbt. The first implementation. |
| [databricks/](databricks/README.md) | PySpark Structured Streaming, Delta Lake, Snowflake, dbt, Streamlit. Built in December 2026. |

## Architecture

### Databricks version

```mermaid
flowchart LR
    E[Entur GBFS] -->|poller| V[(Landing volume)]
    V -->|Structured Streaming<br>AvailableNow| B[(Delta bronze)]
    B -->|validate, MERGE| S[(Delta silver)]
    S -->|Snowflake Spark Connector| R[(Snowflake RAW)]
    R -->|dbt| M[(staging, core, marts)]
    M --> D[Streamlit dashboard]
    H[Trip CSV files] -->|upload| V
    H -->|build_insights.py| D
    E -->|live map only, not stored| D
```

A scheduled Databricks job runs the steps from the poller to the connector as a micro-batch. Trip history is
loaded separately by hand. The dashboard's history pages currently
read summary tables built from the CSV files, not the warehouse. dbt and the
dashboard run outside Databricks.

### GCP version

```mermaid
flowchart LR
    E[Entur GBFS] --> F[Cloud Function]
    F --> P[Pub/Sub]
    F --> G[(Cloud Storage)]
    P -->|Spark Structured Streaming| C[(BigQuery gbfs_feed_cleaned)]
    G -->|Dataproc batch| R[(BigQuery raw)]
    H[Historical trip CSVs] -->|Spark| R
    R -->|dbt| M[(staging, dimensions, facts, marts)]
```

The streaming table `gbfs_feed_cleaned` is not read by the dbt models; they build from the batch-loaded raw tables.

## Comparison

| | GCP | Databricks |
|---|---|---|
| Ingestion | Cloud Function to Pub/Sub and Cloud Storage; Spark streaming and batch jobs | Python poller to a volume; Structured Streaming file source |
| Storage | Cloud Storage JSON, BigQuery tables | Delta bronze and silver |
| Transform | Spark, dbt-bigquery | PySpark, dbt-snowflake |
| Warehouse | BigQuery | Snowflake |
| Orchestration | Cloud Function that submits Dataproc jobs | Databricks job (three tasks, hourly, deployed paused) |
| Dashboard | None | Streamlit |
| Tests and CI | dbt tests; no CI | pytest, dbt tests, GitHub Actions |
| Cost model | Pay per use: Dataproc, BigQuery, Pub/Sub, Storage | Databricks Free Edition (daily quota) and Snowflake credits |
| Free-tier limits | Not designed for a free tier | Serverless only, no always-on streams, limited outbound internet, 30-day Snowflake trial |

## How to run

- [databricks/README.md](databricks/README.md): setup, run order, tests, dashboard.
- [gcp/README.md](gcp/README.md): dbt workflow and job descriptions.
- [docs/](docs/): [architecture](docs/architecture.md), [lineage](docs/lineage.md), [governance](docs/governance.md), [cost](docs/cost.md), [benchmarks](docs/benchmarks/README.md).

## Results

Databricks version. Every figure here comes from a committed file or stays TBD.

| Measure | Value |
|---|---|
| Station status rows per day | TBD (measure after first run) |
| Pipeline job runtime | TBD (measure after first run) |
| Incremental vs full-refresh dbt runtime | TBD (measure after first run) |
| Snowflake credits used | TBD (measure after first run) |

## Notes on honesty

- The Databricks version was re-built in December 2026, after the GCP version.
- It is a **scheduled micro-batch** (`Trigger.AvailableNow`), not an always-on stream. Databricks serverless
  compute does not support continuous or processing-time triggers.
- **Partly run on Databricks:** bronze and silver ran by hand on Free Edition in December 2026
  ([recorded output](docs/runs/2026-12-databricks-first-run.md)). The scheduled job, the Snowflake load and dbt have not run.

| Part | How it has been checked |
|---|---|
| Entur feeds, poller | Run locally against the live feed |
| Parsing, validation, de-duplication (live feeds and trips) | Unit tests on local Spark |
| Dashboard | Run locally on the trip files and the live feed; calculations have unit tests |
| Bronze stream and Delta MERGE | CI tests, and a manual run on Databricks: 10 status readings, 2,510 silver rows, 0 rejects ([output](docs/runs/2026-12-databricks-first-run.md)) |
| dbt models | `dbt parse` only |
| Notebooks | Probe, bronze and silver run by hand; the Snowflake load and trip load not run |
| Job definition, Snowflake setup and load, benchmark script | Not run |

- The GCP code was moved into `gcp/` unchanged and was not re-run.

## License

[MIT](LICENSE)
