-- Regional demand. For demand we want what physically happened, so when an intervention
-- produced two runs we keep the physical one (highest INTERVENTION value).
select
    settlementdate as interval_end,
    regionid as region_id,
    totaldemand as demand_mw,
    availablegeneration as available_generation_mw,
    netinterchange as net_import_mw,
    ss_solar_uigf as semi_sched_solar_available_mw,
    ss_wind_uigf as semi_sched_wind_available_mw,
    month
from {{ source('nemweb', 'dispatchregionsum') }}
qualify row_number() over (
    partition by settlementdate, regionid order by intervention desc, lastchanged desc
) = 1
