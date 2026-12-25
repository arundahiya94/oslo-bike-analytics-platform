{{
    config(
        materialized='incremental',
        incremental_strategy='merge',
        unique_key='station_hour_key'
    )
}}

{% if is_incremental() %}
with changed_dates as (
    -- recompute whole days that received new or late rows
    select distinct report_date
    from {{ ref('fct_station_availability') }}
    where loaded_at > (select coalesce(max(last_loaded_at), '1970-01-01'::timestamp_ntz) from {{ this }})
)
{% endif %}

select
    md5(station_id || '|' || report_date || '|' || report_hour) as station_hour_key,
    station_id,
    report_date,
    report_hour,
    count(*) as snapshot_count,
    avg(num_bikes_available) as avg_bikes_available,
    avg(num_docks_available) as avg_docks_available,
    count_if(num_bikes_available > 0) / count(*) as share_with_bikes,
    max(loaded_at) as last_loaded_at
from {{ ref('fct_station_availability') }}
{% if is_incremental() %}
where report_date in (select report_date from changed_dates)
{% endif %}
group by station_id, report_date, report_hour
