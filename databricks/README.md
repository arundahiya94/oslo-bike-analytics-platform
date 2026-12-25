# Databricks implementation

GBFS to Delta bronze and silver on Databricks, on to Snowflake with the Snowflake Spark Connector, modelled with
dbt and shown in a Streamlit dashboard. Built in December 2026.

> **Status:** not yet run on Databricks or Snowflake. See the [root README](../README.md#notes-on-honesty).

## Folder structure

| Path | Contents |
|---|---|
| `src/oslo_bikes/` | Poller, bronze, silver, Snowflake load |
| `notebooks/` | Connectivity probe, the three job tasks, the trip history load |
| `databricks.yml` | Asset bundle: the scheduled job |
| `scripts/` | Fallback uploader, dbt benchmark, snapshot export |
| `snowflake/setup.sql` | Warehouse, resource monitor, tables, roles, users |
| `dbt/` | Staging views, `dim_stations`, `dim_date`, incremental fact, marts |
| `dashboard/` | Streamlit app |
| `tests/` | pytest |

## Data flow

| Layer | Tables | Behaviour |
|---|---|---|
| Landing | volume `landing/<feed>/YYYY/MM/DD/*.json` | One file per fetch |
| Bronze | `bronze_station_status`, `bronze_station_information` | Raw payload and ingestion time, partitioned by date |
| Silver | `silver_station_status`, `silver_stations`, `silver_rejects` | Typed; one row per station and report time |
| RAW | `OSLO.RAW.STATION_STATUS`, `OSLO.RAW.STATION_INFORMATION`, `OSLO.RAW.TRIPS` | Appended, at least once |
| Models | `STAGING`, `CORE`, `MARTS` | Built by dbt, de-duplicated |

## Run the tests (no accounts)

Needs Python 3.10 to 3.12 and Java 17. From this folder:

```bash
python -m venv ../.venv
../.venv/Scripts/activate            # Linux/macOS: source ../.venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
pytest -rs
```

On Windows without `HADOOP_HOME` the Delta end-to-end test is skipped, because Spark cannot read or write files
there without Hadoop's native binaries. It runs on Linux in CI.

Use a second virtual environment for dbt, so its dependencies do not clash with Spark's:

```bash
python -m venv ../.venv-dbt
../.venv-dbt/Scripts/activate
pip install -r dbt/requirements.txt
```

## Setup and run order

### 1. Databricks Free Edition

1. Create a workspace at <https://www.databricks.com/learn/free-edition>.
2. Add this repository as a Git folder (**Workspace > Create > Git folder**).
3. Run `notebooks/00_connectivity_probe`. It reports whether the workspace can reach Entur and Snowflake.
   Do this **before** starting the Snowflake trial.

| Probe result | What to do |
|---|---|
| Both reachable | Continue |
| Entur blocked | Use the [fallback uploader](#fallback-if-databricks-cannot-reach-entur) and set `polls` to `0` |
| Snowflake blocked | The load task cannot run from Free Edition. Not handled yet; see the limitations below |

### 2. Snowflake

1. Start a trial at <https://signup.snowflake.com>.
2. In a worksheet, replace both `CHANGE_ME` passwords in [snowflake/setup.sql](snowflake/setup.sql) and run it.
3. Run the probe again with your own host (`<orgname>-<accountname>.snowflakecomputing.com`).

### 3. Secrets and environment

Store the loader's settings in a Databricks secret scope (CLI: `databricks auth login` first):

```bash
databricks secrets create-scope oslo_bikes
databricks secrets put-secret oslo_bikes snowflake_host
databricks secrets put-secret oslo_bikes snowflake_loader_user
databricks secrets put-secret oslo_bikes snowflake_loader_password
databricks secrets put-secret oslo_bikes snowflake_database      # OSLO
databricks secrets put-secret oslo_bikes snowflake_raw_schema    # RAW
databricks secrets put-secret oslo_bikes snowflake_warehouse     # OSLO_WH
```

For dbt and the local scripts, copy [.env.example](.env.example) to `.env` and fill it in. `.env` is ignored by git.

### 4. The pipeline job

Either run the notebooks `01_ingest_bronze`, `02_silver`, `03_load_snowflake` in order, or deploy the job:

```bash
databricks bundle validate
databricks bundle deploy
databricks bundle run oslo_bikes_pipeline
```

The hourly schedule is deployed paused. Unpause it in the Jobs page once a manual run succeeds.

### 5. Trip history (one-off)

Download the monthly trip CSV files from Oslo City Bike's open data pages into `data/trips/` (ignored by git),
then upload them to the landing volume and run `notebooks/04_load_trips`:

```bash
databricks fs cp --recursive data/trips dbfs:/Volumes/workspace/oslo_bikes/landing/trips
```

The volume exists once any pipeline notebook has run. Files are read once by name, so upload an updated month
under a new name; rides already loaded are not duplicated.

| Layer | Trip tables |
|---|---|
| Bronze / silver | `bronze_trips` (all columns as text), `silver_trips` (typed, one row per ride) |
| Models | `stg_trips`, `fct_trips`, `mart_station_demand_hourly` |

Trips show demand (departures, arrivals, net flow). They do not show how many bikes a station held.

### 6. dbt

dbt does not read `.env` itself. Export it first, then build.

```bash
# bash
set -a; source .env; set +a
# PowerShell
Get-Content .env | ForEach-Object { if ($_ -match '^([A-Z_]+)=(.*)$') { Set-Item "env:$($Matches[1])" $Matches[2] } }
```

```bash
cd dbt
dbt build --profiles-dir .
dbt source freshness --profiles-dir .
dbt docs generate --profiles-dir . && dbt docs serve --profiles-dir .
```

### 7. Benchmark

For `status`, let the job run for a few days first, so there is data on both sides of the cutoff. With `.env` filled in and
dbt on the path (or `DBT_EXECUTABLE` set):

```bash
python scripts/benchmark_dbt.py --dataset status --repeats 5   # live snapshots, newest 24 hours as new data
python scripts/benchmark_dbt.py --dataset trips --repeats 5    # trip history, newest 7 days of rides as new data
```

See [docs/benchmarks](../docs/benchmarks/README.md) for the method and output files.

### 8. Dashboard

```bash
python scripts/export_snapshot.py      # optional: keeps the app working without Snowflake
streamlit run dashboard/app.py
```

The live page needs no account. The other pages read a snapshot if one exists, otherwise Snowflake. Without
either, the Trips page computes from the files in `data/trips/` and says so. To host it on
[Streamlit Community Cloud](https://share.streamlit.io), set the main file to `databricks/dashboard/app.py`.

## Fallback if Databricks cannot reach Entur

Run the poller on your own machine and upload to the landing volume. Needs `DATABRICKS_HOST` and
`DATABRICKS_TOKEN` in `.env`. Run `01_ingest_bronze` once with `polls` = `0` first, so the volume exists.

```bash
python scripts/poll_and_upload.py --polls 60 --interval 60
```

Then run the job with `polls` = `0`, so it only processes uploaded files.

## Free-tier limitations and how this repo handles them

| Limitation | Handling |
|---|---|
| Serverless compute only | No cluster definitions anywhere |
| Only `AvailableNow` / `Once` streaming triggers | Scheduled micro-batch. A `processing_time` parameter exists for classic clusters; it cannot run on Free Edition and is unverified elsewhere |
| Daily compute quota; compute stops when exceeded | Hourly schedule, deployed paused; few polls per run |
| At most 5 concurrent job tasks | Three tasks in sequence, one run at a time |
| Outbound internet limited to unlisted domains | Probe notebook; fallback uploader for Entur. If Snowflake is blocked, the load task cannot run there |
| No Maven or JAR libraries in notebooks | Uses the Snowflake connector bundled with Databricks (`format("snowflake")`) |
| Snowflake connector on serverless accepts few options, no pre/post actions | Only host, user, password, database, schema and warehouse; the role is the user's default |
| Snowflake trial lasts 30 days | Export a snapshot for the dashboard and commit benchmark files before it ends |

Sources: [Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations),
[serverless limitations](https://docs.databricks.com/aws/en/compute/serverless/limitations),
[Snowflake connector](https://docs.databricks.com/aws/en/archive/connectors/snowflake) (an archived page, so
confirm writes in your workspace).

## Known limits of the design

- The incremental trip fact re-reads the last 3 days of rides (`trip_lookback_days`) plus anything loaded since
  the previous run.
- The incremental fact re-reads the last 3 hours (`lookback_hours`). Data that arrives later than that, such as a
  delayed fallback upload, needs `dbt build --full-refresh`.
- Availability and uptime are shares of observed snapshots, so gaps in polling are not counted as downtime.
- Password authentication is used because the trial allows it and the serverless connector documentation does not
  mention key pairs.
