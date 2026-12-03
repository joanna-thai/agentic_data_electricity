-- One price per region per 5-minute interval.
-- When AEMO intervenes, dispatch runs twice. Settlement prices come from the pricing run
-- (INTERVENTION = 0), so the physical run (INTERVENTION = 1) is dropped here.
select
    settlementdate as interval_end,
    settlementdate - interval 5 minute as interval_start,
    regionid as region_id,
    rrp as price_per_mwh,
    price_status,
    apcflag = 1 as is_administered_price,
    marketsuspendedflag = 1 as is_market_suspended,
    month
from {{ source('nemweb', 'dispatchprice') }}
where intervention = 0
qualify row_number() over (
    partition by settlementdate, regionid order by lastchanged desc, runno desc
) = 1
