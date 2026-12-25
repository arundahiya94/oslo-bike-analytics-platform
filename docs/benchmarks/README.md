# dbt benchmark: incremental versus full refresh

**No results yet.** TBD (measure after first run).

## Method

`databricks/scripts/benchmark_dbt.py` times one pair of incremental models per run:

| `--dataset` | Models | What counts as new data |
|---|---|---|
| `status` | `fct_station_availability`, `mart_station_hourly` | Snapshots loaded in the last `delta-hours` (default 24) |
| `trips` | `fct_trips`, `mart_station_demand_hourly` | Rides started in the last `delta-hours` (default 168) |

Trips are split by ride time because the history is loaded in one go. The input is frozen at the newest value of
that time column when the script starts. Each repeat:

1. Full refresh with data up to `delta-hours` before that point (not timed).
2. Incremental run that adds the remaining rows (timed).
3. Full refresh of all rows up to that point (timed).

It reports median model execution time and median dbt wall clock, and checks that the incremental result has the
same row count as the source. Wall clock includes dbt start-up.

## Output, one folder per run

| File | Contents |
|---|---|
| `summary.md` | Context (row counts, warehouse size) and medians |
| `runs.csv` | Every timed model run with its Snowflake query id |
| `run.log` | dbt console output |

## Reading the result

With only days of snapshots the tables are small, so dbt and query overhead can dominate and incremental may show
little or no gain. The number is reported as measured, whatever it is.
