-- One row per trip. Station ids are prefixed to match the GBFS ids in dim_stations.
select
    trip_key,
    started_at,
    ended_at,
    duration_seconds,
    'YOS:Station:' || start_station_id as start_station_id,
    start_station_name,
    'YOS:Station:' || end_station_id as end_station_id,
    end_station_name,
    loaded_at
from {{ source('raw', 'trips') }}
qualify row_number() over (partition by trip_key order by loaded_at) = 1
