-- Hour x month x state, price and carbon side by side. Local clock time.
select
    region_id,
    any_value(state) as state,
    fy,
    local_month,
    local_hour,
    count(*) as n_intervals,
    avg(price_per_mwh) as avg_price_per_mwh,
    median(price_per_mwh) as median_price_per_mwh,
    avg(case when is_negative_price then 1.0 else 0.0 end) as share_negative_price,
    1000 * sum(emissions_t_per_h) / nullif(sum(generation_mw - unfactored_mw), 0)
        as carbon_intensity_kg_per_mwh,
    sum(renewable_mw) / nullif(sum(generation_mw), 0) as renewable_share
from {{ ref('fct_region_interval') }}
group by region_id, fy, local_month, local_hour
