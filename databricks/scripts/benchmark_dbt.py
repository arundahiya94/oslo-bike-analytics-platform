#!/usr/bin/env python3
"""Measure incremental versus full-refresh runtime of the incremental dbt models.

The input is frozen at `asof` (the newest RAW.loaded_at when the script starts).
Each repeat:

1. baseline (not timed): full-refresh with data loaded up to `asof - delta_hours`
2. incremental (timed):  add the rows loaded after that, up to `asof`
3. full-refresh (timed): rebuild from all rows up to `asof`

Both timed runs end with the same input. Results go to docs/benchmarks/<timestamp>/.

    python scripts/benchmark_dbt.py --dataset status --repeats 5
    python scripts/benchmark_dbt.py --dataset trips --repeats 5

For trips the split is by ride start time, not load time.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DBT_DIR = ROOT / "databricks" / "dbt"
# What each benchmark builds, and the column that splits "already loaded" from "new".
DATASETS = {
    "status": {
        "models": ("fct_station_availability", "mart_station_hourly"),
        "source": "raw.station_status",
        "staging": "staging.stg_station_status",
        "fact": "core.fct_station_availability",
        "time_column": "loaded_at",
        "cap_var": "max_loaded_at",
        "delta_hours": 24,
    },
    # History arrives in one load, so trips are split by ride start time instead.
    "trips": {
        "models": ("fct_trips", "mart_station_demand_hourly"),
        "source": "raw.trips",
        "staging": "staging.stg_trips",
        "fact": "core.fct_trips",
        "time_column": "started_at",
        "cap_var": "max_started_at",
        "delta_hours": 24 * 7,
    },
}

logger = logging.getLogger("benchmark")

FIELDS = (
    "repeat",
    "mode",
    "model",
    "status",
    "execution_seconds",
    "invocation_wall_seconds",
    "rows_affected",
    "query_id",
)


def summarize(rows: list[dict]) -> dict:
    """Median timings per mode and the relative reduction of incremental runs.

    `reduction` is 1 - incremental / full_refresh: negative means incremental was slower.
    """
    summary = {}
    for mode in ("incremental", "full_refresh"):
        mode_rows = [row for row in rows if row["mode"] == mode]
        model_seconds: dict[int, float] = {}
        wall_seconds: dict[int, float] = {}
        for row in mode_rows:
            repeat = row["repeat"]
            model_seconds[repeat] = model_seconds.get(repeat, 0.0) + row["execution_seconds"]
            wall_seconds[repeat] = row["invocation_wall_seconds"]
        summary[mode] = {
            "repeats": len(model_seconds),
            "model_seconds": statistics.median(model_seconds.values()),
            "wall_seconds": statistics.median(wall_seconds.values()),
        }
    for key in ("model_seconds", "wall_seconds"):
        summary[f"reduction_{key}"] = 1 - summary["incremental"][key] / summary["full_refresh"][key]
    return summary


def run_dbt(dbt: str, args: list[str], variables: dict) -> float:
    """Run dbt, log its output and return the wall-clock seconds."""
    command = [dbt, "--no-use-colors", "run", "--profiles-dir", ".", "--vars", json.dumps(variables), *args]
    started = time.perf_counter()
    result = subprocess.run(command, cwd=DBT_DIR, capture_output=True, text=True)
    elapsed = time.perf_counter() - started
    logger.info("dbt run %s %s\n%s", " ".join(args), json.dumps(variables), result.stdout.strip())
    if result.returncode != 0:
        raise RuntimeError(f"dbt failed with exit code {result.returncode}:\n{result.stdout}{result.stderr}")
    return elapsed


def warehouse_size(connection, name: str) -> str:
    with connection.cursor() as cursor:
        cursor.execute(f"show warehouses like '{name}'")
        row = cursor.fetchone()
        columns = [column[0].lower() for column in cursor.description]
    return row[columns.index("size")] if row else "unknown"


def model_results(repeat: int, mode: str, wall_seconds: float) -> list[dict]:
    """Keep only the non-identifying fields of dbt's run_results.json."""
    run_results = json.loads((DBT_DIR / "target" / "run_results.json").read_text(encoding="utf-8"))
    return [
        {
            "repeat": repeat,
            "mode": mode,
            "model": result["unique_id"].split(".")[-1],
            "status": result["status"],
            "execution_seconds": round(result["execution_time"], 3),
            "invocation_wall_seconds": round(wall_seconds, 3),
            "rows_affected": result.get("adapter_response", {}).get("rows_affected"),
            "query_id": result.get("adapter_response", {}).get("query_id"),
        }
        for result in run_results["results"]
    ]


def write_report(out_dir: Path, rows: list[dict], context: dict) -> None:
    with (out_dir / "runs.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    summary = summarize(rows)
    lines = [f"# dbt benchmark {context['started_at']}", ""]
    lines += [f"- {key}: {value}" for key, value in context.items()]
    lines += [
        "",
        "| Mode | Repeats | Median model time (s) | Median dbt wall clock (s) |",
        "|---|---|---|---|",
    ]
    for mode in ("incremental", "full_refresh"):
        values = summary[mode]
        lines.append(
            f"| {mode} | {values['repeats']} | {values['model_seconds']:.2f} | {values['wall_seconds']:.2f} |"
        )
    lines += [
        "",
        "Reduction of incremental versus full refresh (negative means incremental was slower):",
        f"- model execution time: {summary['reduction_model_seconds']:.1%}",
        f"- dbt wall clock: {summary['reduction_wall_seconds']:.1%}",
        "",
    ]
    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv(ROOT / "databricks" / ".env")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from snowflake_client import connect, scalar

    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--dataset", choices=DATASETS, default="status")
    parser.add_argument("--delta-hours", type=float, help="size of the new-data increment")
    parser.add_argument("--dbt", default=os.getenv("DBT_EXECUTABLE") or shutil.which("dbt"))
    args = parser.parse_args()
    if not args.dbt:
        parser.error("dbt not found: activate its environment or pass --dbt")

    dataset = DATASETS[args.dataset]
    delta_hours = args.delta_hours or dataset["delta_hours"]
    cap = dataset["cap_var"]

    started_at = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = ROOT / "docs" / "benchmarks" / f"{started_at}-{args.dataset}"
    out_dir.mkdir(parents=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(out_dir / "run.log", encoding="utf-8")],
    )
    logging.getLogger("snowflake").setLevel(logging.WARNING)

    connection = connect()
    asof = scalar(connection, f"select max({dataset['time_column']}) from {dataset['source']}")
    if asof is None:
        raise SystemExit(f"{dataset['source']} is empty: run the pipeline first")
    cutoff = asof - timedelta(hours=delta_hours)

    count_sql = f"select count(*) from {dataset['staging']} where {dataset['time_column']} <= %s"
    models = ["-s", *dataset["models"]]
    # Creates the views and tables the timed runs depend on.
    with_parents = ["-s", *(f"+{model}" for model in dataset["models"])]
    run_dbt(args.dbt, ["--full-refresh", *with_parents], {cap: str(asof)})
    baseline_rows = scalar(connection, count_sql, (str(cutoff),))
    total_rows = scalar(connection, count_sql, (str(asof),))
    if not 0 < baseline_rows < total_rows:
        raise SystemExit(
            f"Need rows on both sides of the cutoff (baseline={baseline_rows}, total={total_rows}). "
            "Collect more data or change --delta-hours."
        )

    rows: list[dict] = []
    fact_counts = set()
    for repeat in range(1, args.repeats + 1):
        run_dbt(args.dbt, ["--full-refresh", *models], {cap: str(cutoff)})
        for mode, extra in (("incremental", []), ("full_refresh", ["--full-refresh"])):
            wall = run_dbt(args.dbt, [*extra, *models], {cap: str(asof)})
            rows += model_results(repeat, mode, wall)
            fact_counts.add(scalar(connection, f"select count(*) from {dataset['fact']}"))

    context = {
        "started_at": started_at,
        "dataset": args.dataset,
        "warehouse": os.getenv("SNOWFLAKE_WAREHOUSE", "OSLO_WH"),
        "warehouse_size": warehouse_size(connection, os.getenv("SNOWFLAKE_WAREHOUSE", "OSLO_WH")),
        "frozen_asof_utc": str(asof),
        "delta_hours": delta_hours,
        "source_rows_before_cutoff": baseline_rows,
        "source_rows_total": total_rows,
        "new_rows_in_increment": total_rows - baseline_rows,
        "fact_row_counts_after_timed_runs": sorted(fact_counts),
        "incremental_matches_full_refresh": fact_counts == {total_rows},
    }
    write_report(out_dir, rows, context)
    logger.info("Results written to %s", out_dir)

    # Leave the models complete for the dashboard.
    run_dbt(args.dbt, ["--full-refresh", *models], {})
    connection.close()


if __name__ == "__main__":
    main()
