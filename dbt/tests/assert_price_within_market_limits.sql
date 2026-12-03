-- Every 5-minute price must sit between that year's market price floor and cap.
-- The cap is indexed every 1 July, so a fixed number would be wrong in three of four years.
select region_id, interval_end, price_per_mwh, market_price_floor, market_price_cap
from {{ ref('fct_region_interval') }}
where price_per_mwh > market_price_cap
    or price_per_mwh < market_price_floor
    or market_price_cap is null
