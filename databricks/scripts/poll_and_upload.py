#!/usr/bin/env python3
"""Fallback ingestion for when Databricks cannot reach Entur.

Polls the feeds from this machine and uploads each response to the landing
volume. Then run the job with `polls=0`.

Needs DATABRICKS_HOST and DATABRICKS_TOKEN (see `.env.example`).

    python scripts/poll_and_upload.py --polls 30
    python scripts/poll_and_upload.py --local-dir ./data/landing   # no account needed
"""

from __future__ import annotations

import argparse
import io
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oslo_bikes import gbfs  # noqa: E402
from oslo_bikes.config import PipelineConfig  # noqa: E402


def volume_writer(landing_path: str):
    from databricks.sdk import WorkspaceClient

    client = WorkspaceClient()

    def write(relative_path: str, body: str) -> None:
        client.files.upload(
            f"{landing_path}/{relative_path}", io.BytesIO(body.encode("utf-8")), overwrite=True
        )

    return write


def main() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass

    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--polls", type=int, default=1)
    parser.add_argument("--interval", type=int, default=60, help="seconds between status polls")
    parser.add_argument("--catalog", default="workspace")
    parser.add_argument("--schema", default="oslo_bikes")
    parser.add_argument("--local-dir", help="write to a local folder instead of a volume")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.local_dir:
        write = gbfs.write_to_directory(args.local_dir)
    else:
        write = volume_writer(PipelineConfig.for_unity_catalog(args.catalog, args.schema).landing_path)

    written = gbfs.poll(write, polls=args.polls, interval_seconds=args.interval)
    logging.info("Wrote %d files", written)


if __name__ == "__main__":
    main()
