#!/usr/bin/env python3
"""Export the marts to Parquet so the dashboard works without a Snowflake account.

    python scripts/export_snapshot.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "dashboard"))


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv(HERE.parent / ".env")
    from data import SNAPSHOT_DIR, TABLES, query
    from snowflake_client import connect

    SNAPSHOT_DIR.mkdir(exist_ok=True)
    meta = {"exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows": {}}
    with connect() as connection:
        for name, sql in TABLES.items():
            frame = query(connection, sql)
            frame.to_parquet(SNAPSHOT_DIR / f"{name}.parquet", index=False)
            meta["rows"][name] = len(frame)
    (SNAPSHOT_DIR / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Wrote {meta['rows']} to {SNAPSHOT_DIR}")


if __name__ == "__main__":
    main()
