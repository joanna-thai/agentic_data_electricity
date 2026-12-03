-- No missing or duplicated intervals: each region has exactly 288 five-minute prices per
-- NEM day (the NEM clock has no daylight saving, so no 23- or 25-hour days).
select region_id, cast(interval_start as date) as nem_date, count(*) as n
from {{ ref('fct_region_interval') }}
group by all
having count(*) != 288
