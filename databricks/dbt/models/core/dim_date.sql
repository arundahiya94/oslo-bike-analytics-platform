-- Calendar from the first observed local date to today.
with bounds as (
    select
        coalesce(min(report_date), current_date()) as first_date,
        current_date() as last_date
    from {{ ref('fct_station_availability') }}
),

spine as (
    select row_number() over (order by seq4()) - 1 as day_offset
    from table(generator(rowcount => 3660))
)

select
    dateadd(day, spine.day_offset, bounds.first_date) as date_day,
    year(date_day) as year,
    month(date_day) as month,
    day(date_day) as day_of_month,
    dayofweekiso(date_day) as iso_weekday,
    dayofweekiso(date_day) >= 6 as is_weekend
from spine
cross join bounds
where dateadd(day, spine.day_offset, bounds.first_date) <= bounds.last_date
