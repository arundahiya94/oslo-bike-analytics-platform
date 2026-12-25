"""Snowflake connection for the local scripts, using the dbt credentials."""

from __future__ import annotations

import os


def connect():
    import snowflake.connector

    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_DBT_USER"],
        password=os.environ["SNOWFLAKE_DBT_PASSWORD"],
        role="OSLO_TRANSFORMER",
        warehouse=os.getenv("SNOWFLAKE_WAREHOUSE", "OSLO_WH"),
        database=os.getenv("SNOWFLAKE_DATABASE", "OSLO"),
    )


def scalar(connection, sql: str, params: tuple = ()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchone()[0]
