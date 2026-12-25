import re
from pathlib import Path

import pytest

from oslo_bikes import snowflake_load as load

SETUP_SQL = (Path(__file__).parents[1] / "snowflake" / "setup.sql").read_text(encoding="utf-8")


def ddl_columns(table: str) -> tuple[str, ...]:
    body = re.search(rf"CREATE TABLE IF NOT EXISTS OSLO\.RAW\.{table} \((.*?)\n\);", SETUP_SQL, re.S)
    return tuple(line.split()[0] for line in body.group(1).strip().splitlines())


@pytest.mark.parametrize(
    "table, columns",
    [
        (load.STATUS_TABLE, load.STATUS_COLUMNS),
        (load.STATION_TABLE, load.STATION_COLUMNS),
        (load.TRIP_TABLE, load.TRIP_COLUMNS),
    ],
)
def test_column_order_matches_the_snowflake_tables(table, columns):
    # The connector maps appended columns by position.
    assert ddl_columns(table) == columns


def test_options_come_from_the_lookup():
    options = load.connector_options(lambda name: f"<{name}>")
    assert options["host"] == "<SNOWFLAKE_HOST>"
    assert options["sfUser"] == "<SNOWFLAKE_LOADER_USER>"


def test_missing_settings_are_named():
    with pytest.raises(KeyError, match="SNOWFLAKE_LOADER_PASSWORD"):
        load.connector_options(lambda name: None if name.endswith("PASSWORD") else "x")


def test_prepare_selects_the_load_columns(bronze):
    from conftest import fixture_text

    from oslo_bikes import silver

    frame = bronze((fixture_text("station_status"), "2026-12-25 11:48:00", "a"))
    prepared = load.prepare(silver.clean_status(frame), load.STATUS_COLUMNS)
    assert tuple(prepared.columns) == load.STATUS_COLUMNS
    assert prepared.count() == 3
