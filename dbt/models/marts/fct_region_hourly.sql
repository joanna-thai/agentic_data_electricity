-- Hourly roll-up on the NEM clock (no daylight-saving gaps, every day has 24 hours).
-- Used by the forecaster and by Power BI. Prices are simple means of the twelve 5-minute
-- prices, which is how 5-minute settlement turns into an hourly cost for flat load.
select
    region_id,
    hour_start_nem,
    cast(hour_start_nem as date) as nem_date,
    hour(hour_start_nem) as nem_hour,
    any_value(fy) as fy,
    count(*) as n_intervals,
    avg(price_per_mwh) as price_per_mwh,
    max(price_per_mwh) as max_price_per_mwh,
    avg(demand_mw) as demand_mw,
    avg(generation_mw) as generation_mw,
    1000 * sum(emissions_t_per_h) / nullif(sum(generation_mw - unfactored_mw), 0)
        as carbon_intensity_kg_per_mwh,
    sum(renewable_mw) / nullif(sum(generation_mw), 0) as renewable_share,
    avg(wind_mw) as wind_mw,
    avg(solar_mw) as solar_mw
from {{ ref('fct_region_interval') }}
group by region_id, hour_start_nem
