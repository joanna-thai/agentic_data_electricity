-- Market price cap (MPC, a.k.a. VOLL) and floor. The cap is indexed every 1 July.
select distinct on (effective_date)
    strptime(effectivedate, '%Y/%m/%d %H:%M:%S') as effective_date,
    try_cast(voll as double) as market_price_cap,
    try_cast(marketpricefloor as double) as market_price_floor,
    try_cast(administered_price_threshold as double) as cumulative_price_threshold
from {{ source('nemweb', 'market_price_thresholds') }}
order by effective_date asc, try_cast(versionno as integer) desc, snapshot_month desc
