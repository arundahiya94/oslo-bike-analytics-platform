{{
    config(
        materialized='incremental',
        incremental_strategy='merge',
        unique_key='station_hour_key'
    )
}}

with
{% if is_incremental() %}
changed as (
    select start_date, end_date
    from {{ ref('fct_trips') }}
    where transformed_at > (
        select coalesce(max(last_transformed_at), '1970-01-01'::timestamp_ntz) from {{ this }}
    )
),

-- recompute whole days touched by a new trip, on either end of the ride
changed_dates as (
    select start_date as report_date from changed
    union
    select end_date from changed
),
{% endif %}

events as (
    select
        start_station_id as station_id,
        start_station_name as station_name,
        start_date as report_date,
        start_hour as report_hour,
        1 as departure,
        0 as arrival,
        transformed_at
    from {{ ref('fct_trips') }}
    union all
    select end_station_id, end_station_name, end_date, end_hour, 0, 1, transformed_at
    from {{ ref('fct_trips') }}
)

select
    md5(station_id || '|' || report_date || '|' || report_hour) as station_hour_key,
    station_id,
    max(station_name) as station_name,
    report_date,
    report_hour,
    sum(departure) as departures,
    sum(arrival) as arrivals,
    sum(arrival) - sum(departure) as net_flow,
    max(transformed_at) as last_transformed_at
from events
{% if is_incremental() %}
where report_date in (select report_date from changed_dates)
{% endif %}
group by station_id, report_date, report_hour
