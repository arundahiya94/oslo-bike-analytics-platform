select *
from {{ ref('mart_station_daily') }}
where availability_share not between 0 and 1
   or empty_share not between 0 and 1
   or uptime_share not between 0 and 1
