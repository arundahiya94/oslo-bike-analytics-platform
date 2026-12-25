#!/usr/bin/env python3
"""Measure incremental versus full-refresh runtime of the incremental dbt models.

The input is frozen at `asof` (the newest RAW.loaded_at when the script starts).
Each repeat:

1. baseline (not timed): full-refresh with data loaded up to `asof - delta_hours`
2. incremental (timed):  add the rows loaded after that, up to `asof`
3. full-refresh (timed): rebuild from all rows up to `asof`

Both timed runs end with the same input. Results go to docs/benchmarks/<timestamp>/.

    python scripts/benchmark_dbt.py --repeats 5 --delta-hours 24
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
MODELS = ("fct_station_availability", "mart_station_hourly")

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

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--delta-hours", type=float, default=24, help="size of the new-data increment")
    parser.add_argument("--dbt", default=os.getenv("DBT_EXECUTABLE") or shutil.which("dbt"))
    args = parser.parse_args()
    if not args.dbt:
        parser.error("dbt not found: activate its environment or pass --dbt")

    started_at = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = ROOT / "docs" / "benchmarks" / started_at
    out_dir.mkdir(parents=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(out_dir / "run.log", encoding="utf-8")],
    )
    logging.getLogger("snowflake").setLevel(logging.WARNING)

    connection = connect()
    asof = scalar(connection, "select max(loaded_at) from raw.station_status")
    if asof is None:
        raise SystemExit("RAW.STATION_STATUS is empty: run the pipeline first")
    cutoff = asof - timedelta(hours=args.delta_hours)

    count_sql = "select count(*) from staging.stg_station_status where loaded_at <= %s"
    models = ["-s", *MODELS]
    # Creates the views and tables the timed runs depend on.
    with_parents = ["-s", *(f"+{model}" for model in MODELS)]
    run_dbt(args.dbt, ["--full-refresh", *with_parents], {"max_loaded_at": str(asof)})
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
        run_dbt(args.dbt, ["--full-refresh", *models], {"max_loaded_at": str(cutoff)})
        for mode, extra in (("incremental", []), ("full_refresh", ["--full-refresh"])):
            wall = run_dbt(args.dbt, [*extra, *models], {"max_loaded_at": str(asof)})
            rows += model_results(repeat, mode, wall)
            fact_counts.add(scalar(connection, "select count(*) from core.fct_station_availability"))

    context = {
        "started_at": started_at,
        "warehouse": os.getenv("SNOWFLAKE_WAREHOUSE", "OSLO_WH"),
        "warehouse_size": warehouse_size(connection, os.getenv("SNOWFLAKE_WAREHOUSE", "OSLO_WH")),
        "frozen_asof_utc": str(asof),
        "delta_hours": args.delta_hours,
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
