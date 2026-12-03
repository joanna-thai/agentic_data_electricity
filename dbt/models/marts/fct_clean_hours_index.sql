-- The published Clean Hours index: for each state, season and local hour in the index year,
-- how cheap and how clean that hour is, ranked within the state-season.
-- clean_hours_score blends the two percentile ranks equally (0 = best on both).
with base as (
    select
        region_id,
        any_value(state) as state,
        season,
        local_hour,
        count(*) as n_intervals,
        avg(price_per_mwh) as avg_price_per_mwh,
        median(price_per_mwh) as median_price_per_mwh,
        avg(case when is_negative_price then 1.0 else 0.0 end) as share_negative_price,
        1000 * sum(emissions_t_per_h) / nullif(sum(generation_mw - unfactored_mw), 0)
            as carbon_intensity_kg_per_mwh,
        sum(renewable_mw) / nullif(sum(generation_mw), 0) as renewable_share
    from {{ ref('fct_region_interval') }}
    where fy = {{ var('index_fy') }}
    group by region_id, season, local_hour
),

ranked as (
    select
        *,
        rank() over w_price as price_rank,
        rank() over w_carbon as carbon_rank,
        percent_rank() over w_price as price_pct,
        percent_rank() over w_carbon as carbon_pct
    from base
    window
        w_price as (partition by region_id, season order by avg_price_per_mwh),
        w_carbon as (partition by region_id, season order by carbon_intensity_kg_per_mwh)
)

select
    {{ var('index_fy') }} as fy,
    *,
    0.5 * price_pct + 0.5 * carbon_pct as clean_hours_score,
    rank() over (partition by region_id, season order by 0.5 * price_pct + 0.5 * carbon_pct)
    <= 4 as is_clean_hour
from ranked
