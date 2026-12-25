#!/usr/bin/env python3
"""Turn local trip files, collected snapshots and weather into the dashboard's summary tables.

python scripts/build_insights.py              # trips in data/trips, snapshots in data/landing
python scripts/build_insights.py --no-weather # without calling Open-Meteo
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "dashboard"))
sys.path.insert(0, str(HERE.parent / "src"))

import insights  # noqa: E402
import weather  # noqa: E402
from oslo_bikes.trips import CSV_COLUMNS  # noqa: E402

logger = logging.getLogger("build_insights")

USED = [c for c in CSV_COLUMNS if c != "duration" and not c.endswith("description")]


def read_trips(folder: Path) -> tuple[dict, pd.DataFrame]:
    """Aggregate one file at a time, and report what each file contained."""
    parts, quality, keys = [], [], []
    files = sorted(folder.glob("*.csv"))
    if not files:
        raise SystemExit(f"No CSV files in {folder}")
    for path in files:
        header = tuple(pd.read_csv(path, nrows=0).columns)
        if header != CSV_COLUMNS:
            raise SystemExit(f"{path.name}: unexpected columns {header}")
        trips, stats = insights.prepare_trips(pd.read_csv(path, usecols=USED, dtype=str))
        parts.append(insights.aggregate_trips(trips))
        keys.append(pd.util.hash_pandas_object(trips[insights.IDENTITY], index=False))
        stats |= {
            "file": path.name,
            "valid": len(trips),
            "first_day": trips["date"].min(),
            "last_day": trips["date"].max(),
        }
        quality.append(stats)
        logger.info("%s: %d rows, %d valid", path.name, stats["rows"], stats["valid"])
    overlap = int(pd.concat(keys).duplicated().sum())
    if overlap:
        # summed aggregates cannot drop these after the fact
        raise SystemExit(f"{overlap} trips appear in more than one file. Remove the overlapping file.")
    return insights.combine(parts), pd.DataFrame(quality)


def read_status(landing: Path) -> list[dict]:
    bodies = []
    for path in sorted((landing / "station_status").rglob("*.json")):
        try:
            bodies.append(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            logger.warning("Skipped unreadable %s", path.name)  # the poller may still be writing it
    return bodies


def read_capacity(landing: Path) -> dict[str, int]:
    files = sorted((landing / "station_information").rglob("*.json"))
    if not files:
        return {}
    stations = json.loads(files[-1].read_text(encoding="utf-8"))["data"]["stations"]
    return {s["station_id"].split(":")[-1]: s.get("capacity") for s in stations}


def build(trips_dir: Path, landing: Path, out: Path, fetch_weather=weather.fetch) -> dict:
    tables, quality = read_trips(trips_dir)
    tables["quality"] = quality

    capacity = read_capacity(landing)
    tables["stations"]["capacity"] = tables["stations"]["station_id"].map(capacity).astype("Int64")

    daily = tables["daily"]
    out.mkdir(parents=True, exist_ok=True)
    if fetch_weather:
        try:
            tables["weather"] = fetch_weather(daily["date"].min().date(), daily["date"].max().date())
        except Exception as exc:  # the other tables are still worth writing
            logger.warning("No weather: %s", exc)

    bodies = read_status(landing)
    if bodies:
        tables["reliability"], tables["coverage"] = insights.station_snapshots(bodies)

    for name, table in tables.items():
        table.to_parquet(out / f"{name}.parquet", index=False)
    meta = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "trips": int(daily["trips"].sum()),
        "first_day": str(daily["date"].min().date()),
        "last_day": str(daily["date"].max().date()),
        "status_polls": len(bodies),
        "missing_days": [str(d) for d in insights.missing_days(daily["date"])],
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    data = HERE.parent / "data"
    parser.add_argument("--trips-dir", type=Path, default=data / "trips")
    parser.add_argument("--landing-dir", type=Path, default=data / "landing")
    parser.add_argument("--out", type=Path, default=HERE.parent / "dashboard" / "insights")
    parser.add_argument("--no-weather", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    fetch = None if args.no_weather else weather.fetch
    meta = build(args.trips_dir, args.landing_dir, args.out, fetch)
    logger.info("Wrote %s: %s", args.out, meta)


if __name__ == "__main__":
    main()
