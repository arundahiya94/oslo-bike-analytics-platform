-- Availability and uptime per station per day. Both are shares of observed snapshots,
-- so they depend on how often the feed was polled; snapshot_count shows the coverage.
select
    f.station_id,
    s.station_name,
    s.lat,
    s.lon,
    f.report_date,
    count(*) as snapshot_count,
    avg(f.num_bikes_available) as avg_bikes_available,
    avg(f.num_docks_available) as avg_docks_available,
    count_if(f.num_bikes_available > 0) / count(*) as availability_share,
    count_if(f.num_bikes_available = 0) / count(*) as empty_share,
    count_if(f.is_installed and f.is_renting and f.is_returning) / count(*) as uptime_share,
    min(f.reported_at) as first_reported_at,
    max(f.reported_at) as last_reported_at
from {{ ref('fct_station_availability') }} as f
left join {{ ref('dim_stations') }} as s
    on f.station_id = s.station_id
group by f.station_id, s.station_name, s.lat, s.lon, f.report_date
