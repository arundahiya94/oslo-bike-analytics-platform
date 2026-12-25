select
    station_id,
    station_name,
    lat,
    lon,
    address,
    cross_street,
    capacity,
    is_virtual_station,
    feed_updated_at as metadata_updated_at
from {{ ref('stg_station_information') }}
