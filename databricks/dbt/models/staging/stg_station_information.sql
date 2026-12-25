-- Latest metadata per station.
select
    station_id,
    station_name,
    lat,
    lon,
    address,
    cross_street,
    capacity,
    is_virtual_station,
    feed_updated_at
from {{ source('raw', 'station_information') }}
qualify row_number() over (partition by station_id order by feed_updated_at desc, loaded_at desc) = 1
