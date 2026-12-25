select station_id, report_date
from {{ ref('mart_station_daily') }}
group by station_id, report_date
having count(*) > 1
