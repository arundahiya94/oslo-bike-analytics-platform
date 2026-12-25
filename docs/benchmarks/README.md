# dbt benchmark: incremental versus full refresh

**No results yet.** TBD (measure after first run).

## Method

`databricks/scripts/benchmark_dbt.py` times the two incremental models (`fct_station_availability`,
`mart_station_hourly`). The input is frozen at the newest `loaded_at` when the script starts. Each repeat:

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

With only days of data the tables are small, so dbt and query overhead can dominate and incremental may show
little or no gain. The number is reported as measured, whatever it is.
