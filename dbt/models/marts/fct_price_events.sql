-- Price events by gaps-and-islands: consecutive spike intervals in one region (gaps of up
-- to `spike_merge_gap_minutes` allowed) form one event.
-- severity_mwh_dollars = sum over the event of (price - floor) x 5/60 h, i.e. how many
-- dollars above `spike_excess_floor` one MWh of flat load would have paid.
with spikes as (
    select
        region_id,
        interval_end,
        price_per_mwh,
        market_price_cap,
        demand_mw,
        lag(interval_end) over (partition by region_id order by interval_end) as prev_end
    from {{ ref('fct_region_interval') }}
    where price_per_mwh >= {{ var('spike_threshold') }}
),

islands as (
    select
        *,
        sum(
            case
                when
                    prev_end is null
                    or interval_end - prev_end > interval ({{ var('spike_merge_gap_minutes') }}) minute
                    then 1
                else 0
            end
        ) over (partition by region_id order by interval_end) as island
    from spikes
)

select
    region_id || '_' || strftime(min(interval_end) - interval 5 minute, '%Y%m%d%H%M') as event_id,
    region_id,
    min(interval_end) - interval 5 minute as start_nem,
    max(interval_end) as end_nem,
    count(*) as n_spike_intervals,
    max(price_per_mwh) as peak_price_per_mwh,
    arg_max(interval_end, price_per_mwh) as peak_interval_end,
    avg(price_per_mwh) as mean_spike_price_per_mwh,
    sum(greatest(price_per_mwh - {{ var('spike_excess_floor') }}, 0)) * 5.0 / 60
        as severity_mwh_dollars,
    max(demand_mw) as peak_demand_mw,
    any_value(market_price_cap) as market_price_cap,
    max(price_per_mwh) >= 0.99 * any_value(market_price_cap) as hit_price_cap,
    {{ financial_year('min(interval_end) - interval 5 minute') }} as fy
from islands
group by region_id, island
