{{
    config(
        materialized='incremental',
        incremental_strategy='merge',
        unique_key='trip_key',
        cluster_by=['start_date']
    )
}}

select
    trip_key,
    started_at,
    ended_at,
    duration_seconds,
    start_station_id,
    start_station_name,
    end_station_id,
    end_station_name,
    -- calendar fields are in Oslo local time
    to_date(convert_timezone('UTC', 'Europe/Oslo', started_at)) as start_date,
    hour(convert_timezone('UTC', 'Europe/Oslo', started_at)) as start_hour,
    to_date(convert_timezone('UTC', 'Europe/Oslo', ended_at)) as end_date,
    hour(convert_timezone('UTC', 'Europe/Oslo', ended_at)) as end_hour,
    loaded_at,
    current_timestamp()::timestamp_ntz as transformed_at
from {{ ref('stg_trips') }}
where true
{% if var('max_started_at') %}
    and started_at <= '{{ var("max_started_at") }}'::timestamp_ntz
{% endif %}
{% if is_incremental() %}
    -- recent trips, plus anything loaded since the last run (such as an older month added later)
    and (
        started_at >= (
            select coalesce(
                dateadd(day, -{{ var('trip_lookback_days') }}, max(started_at)),
                '1970-01-01'::timestamp_ntz
            )
            from {{ this }}
        )
        or loaded_at > (select coalesce(max(loaded_at), '1970-01-01'::timestamp_ntz) from {{ this }})
    )
{% endif %}
