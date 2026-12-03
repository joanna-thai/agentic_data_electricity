-- Generation must be present for at least 99.9% of intervals in each region, and the share
-- of generation without an emission factor must stay under 0.5%.
{{ config(severity = 'warn') }}
select
    region_id,
    avg(case when generation_mw is null then 1.0 else 0.0 end) as share_missing_generation,
    sum(unfactored_mw) / sum(generation_mw) as share_unfactored
from {{ ref('fct_region_interval') }}
group by region_id
having share_missing_generation > 0.001 or share_unfactored > 0.005
