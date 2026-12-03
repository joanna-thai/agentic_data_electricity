-- Region and dispatch type of each DUID, as registered during each snapshot month.
with src as (
    select
        snapshot_month,
        duid,
        strptime(start_date, '%Y/%m/%d %H:%M:%S') as start_date,
        strptime(end_date, '%Y/%m/%d %H:%M:%S') as end_date,
        dispatchtype as dispatch_type,
        regionid as region_id,
        stationid as station_id,
        schedule_type,
        strptime(snapshot_month || '-01', '%Y-%m-%d') as month_start
    from {{ source('nemweb', 'dudetailsummary') }}
)

select
    snapshot_month,
    duid,
    dispatch_type,
    region_id,
    station_id,
    schedule_type,
    start_date,
    end_date
from src
where
    start_date < month_start + interval 1 month
    and end_date > month_start
qualify row_number() over (partition by snapshot_month, duid order by start_date desc) = 1
