{{
    config(
        materialized='incremental',
        incremental_strategy='merge',
        unique_key='status_key',
        cluster_by=['report_date']
    )
}}

select
    status_key,
    station_id,
    reported_at,
    -- calendar fields are in Oslo local time
    to_date(convert_timezone('UTC', 'Europe/Oslo', reported_at)) as report_date,
    hour(convert_timezone('UTC', 'Europe/Oslo', reported_at)) as report_hour,
    num_bikes_available,
    num_docks_available,
    num_ebikes_available,
    is_installed,
    is_renting,
    is_returning,
    loaded_at
from {{ ref('stg_station_status') }}
where true
{% if var('max_loaded_at') %}
    and loaded_at <= '{{ var("max_loaded_at") }}'::timestamp_ntz
{% endif %}
{% if is_incremental() %}
    and reported_at >= (
        select coalesce(
            dateadd(hour, -{{ var('lookback_hours') }}, max(reported_at)),
            '1970-01-01'::timestamp_ntz
        )
        from {{ this }}
    )
{% endif %}
