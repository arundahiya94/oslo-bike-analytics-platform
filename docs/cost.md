# Cost

## Controls

| Control | Setting |
|---|---|
| Warehouse | One `XSMALL`, `AUTO_SUSPEND = 60`, starts suspended |
| Resource monitor | 30 credits per month: notify at 75%, suspend at 100% |
| Job schedule | Hourly, deployed paused |
| Databricks | Free Edition, so no bill; a daily compute quota instead |

## What drives the cost

Snowflake bills a running warehouse per second, with a 60-second minimum each time it resumes. Every load resumes
`OSLO_WH` and it then idles until auto-suspend, so **how often the job runs matters more than how much data it
moves**. Loading less often is the first thing to change if credits run short. The monitor is a hard stop: once
suspended, loads and dbt runs fail until the quota is raised or the month rolls over. A resource monitor covers
warehouses only, not serverless Snowflake features or storage.

## Measured consumption

TBD (measure after first run). Take it from `SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY`:

```sql
select date_trunc('day', start_time) as day, sum(credits_used) as credits
from snowflake.account_usage.warehouse_metering_history
where warehouse_name = 'OSLO_WH'
group by 1
order by 1;
```
