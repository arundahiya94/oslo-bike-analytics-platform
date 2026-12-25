# Governance

## Roles and grants

Defined in [databricks/snowflake/setup.sql](../databricks/snowflake/setup.sql). Not yet applied to an account.

| Role | Used by | Can | Cannot |
|---|---|---|---|
| `OSLO_LOADER` | Spark load task | Insert and select on the two `RAW` tables, create a stage in `RAW` | Read or change models |
| `OSLO_TRANSFORMER` | dbt, benchmark, snapshot export | Read `RAW`, create and own the model schemas, operate the warehouse | Write to `RAW` |
| `OSLO_REPORTER` | Dashboard | Select from `CORE` and `MARTS` | Read `RAW`, write anything |

The loader has its own user. The dbt user also holds `OSLO_REPORTER` so the dashboard can run locally; for a
hosted dashboard, create a separate user that holds only `OSLO_REPORTER`.

## Personal data

- The GBFS feeds used here describe **stations**: location, capacity and counts of bikes and docks. They contain
  **no personal data**.
- The Databricks trip history (`databricks/data/trips/`, not committed) has ride times and stations, with no
  rider identifier. A three-ride sample is committed as a test fixture.
- The historical trip files under `gcp/data/` hold trip times, durations and start and end stations, with no user
  or bike identifier.

## Secrets

- Databricks reads Snowflake credentials from a secret scope.
- Local tools read environment variables; `.env` is ignored by git and [.env.example](../databricks/.env.example)
  holds no values.
- `dbt/profiles.yml` contains only `env_var()` references.
- CI uses placeholder values and has no cloud credentials.

## Quality checks

- Silver rejects unparseable payloads and records missing required fields, and keeps them in `silver_rejects`.
- dbt tests cover keys, not-null columns, the station relationship, the daily grain and share ranges.

## Lineage

See [lineage.md](lineage.md).
