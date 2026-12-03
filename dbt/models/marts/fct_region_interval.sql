-- The core fact: one row per region per 5-minute dispatch interval.
--
-- Time handling (see docs/gotchas.md):
--   * AEMO timestamps are interval-ENDING, in NEM time (AEST, UTC+10, no daylight saving).
--   * interval_start = interval_end - 5 minutes; all hour-of-day logic uses the start.
--   * Households live on local clock time, so local_* columns convert NEM time to each
--     state's zone. SA is UTC+9:30/+10:30, so its local hours straddle NEM half-hours.
with gen as (
    select
        interval_end,
        region_id,
        sum(generation_mw) as generation_mw,
        sum(emissions_t_per_h) as emissions_t_per_h,
        sum(unfactored_mw) as unfactored_mw,
        sum(generation_mw) filter (where is_renewable) as renewable_mw,
        sum(generation_mw) filter (where fuel_group in ('coal_black', 'coal_brown')) as coal_mw,
        sum(generation_mw) filter (where fuel_group = 'gas') as gas_mw,
        sum(generation_mw) filter (where fuel_group = 'hydro') as hydro_mw,
        sum(generation_mw) filter (where fuel_group = 'wind') as wind_mw,
        sum(generation_mw) filter (where fuel_group = 'solar') as solar_mw,
        sum(generation_mw) filter (where fuel_group = 'battery') as battery_mw,
        sum(storage_charging_mw) as storage_charging_mw
    from {{ ref('int_region_generation_5min') }}
    group by all
),

joined as (
    select
        p.interval_end,
        p.interval_start,
        p.region_id,
        r.state,
        r.timezone,
        p.price_per_mwh,
        p.is_administered_price,
        p.is_market_suspended,
        t.market_price_cap,
        t.market_price_floor,
        d.demand_mw,
        d.net_import_mw,
        g.generation_mw,
        g.emissions_t_per_h,
        g.unfactored_mw,
        coalesce(g.renewable_mw, 0) as renewable_mw,
        coalesce(g.coal_mw, 0) as coal_mw,
        coalesce(g.gas_mw, 0) as gas_mw,
        coalesce(g.hydro_mw, 0) as hydro_mw,
        coalesce(g.wind_mw, 0) as wind_mw,
        coalesce(g.solar_mw, 0) as solar_mw,
        coalesce(g.battery_mw, 0) as battery_mw,
        coalesce(g.storage_charging_mw, 0) as storage_charging_mw,
        timezone(r.timezone, timezone('UTC', p.interval_start - interval 10 hour)) as local_start
    from {{ ref('stg_dispatch_price') }} as p
    inner join {{ ref('dim_region') }} as r on p.region_id = r.region_id
    left join {{ ref('stg_region_sum') }} as d
        on
            p.interval_end = d.interval_end
            and p.region_id = d.region_id
    left join gen as g
        on
            p.interval_end = g.interval_end
            and p.region_id = g.region_id
    asof left join {{ ref('stg_price_thresholds') }} as t
        on p.interval_start >= t.effective_date
)

select
    *,
    1000 * emissions_t_per_h / nullif(generation_mw - unfactored_mw, 0)
        as carbon_intensity_kg_per_mwh,
    renewable_mw / nullif(generation_mw, 0) as renewable_share,
    price_per_mwh < 0 as is_negative_price,
    price_per_mwh >= 0.99 * market_price_cap as is_at_price_cap,
    cast(local_start as date) as local_date,
    hour(local_start) as local_hour,
    month(local_start) as local_month,
    {{ au_season('month(local_start)') }} as season,
    -- Financial year follows the market clock, so every region's year has the same intervals.
    {{ financial_year('interval_start') }} as fy,
    date_trunc('hour', interval_start) as hour_start_nem
from joined
