-- One row per (station, reported time). QUALIFY partitions by reported_at, so filters on
-- reported_at from downstream incremental models can be pushed into the source scan.
select
    md5(station_id || '|' || to_varchar(reported_at, 'YYYY-MM-DD HH24:MI:SS.FF3')) as status_key,
    station_id,
    reported_at,
    num_bikes_available,
    num_docks_available,
    num_ebikes_available,
    is_installed,
    is_renting,
    is_returning,
    ingested_at,
    loaded_at
from {{ source('raw', 'station_status') }}
qualify row_number() over (partition by station_id, reported_at order by loaded_at) = 1
