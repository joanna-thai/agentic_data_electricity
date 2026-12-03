-- "When should I charge my EV in SA?" The best contiguous 3-hour window per state and
-- season in the index year: cheapest, cleanest, and best blended. Windows may wrap midnight.
with idx as (
    select * from {{ ref('fct_clean_hours_index') }}
),

starts as (
    select distinct
        region_id,
        state,
        season,
        local_hour as start_hour
    from idx
),

windows as (
    select
        s.region_id,
        s.state,
        s.season,
        s.start_hour,
        avg(i.avg_price_per_mwh) as avg_price_per_mwh,
        avg(i.carbon_intensity_kg_per_mwh) as carbon_intensity_kg_per_mwh,
        avg(i.clean_hours_score) as clean_hours_score
    from starts as s
    inner join idx as i
        on
            s.region_id = i.region_id
            and s.season = i.season
            and (i.local_hour - s.start_hour + 24) % 24 < 3
    group by all
),

picked as (
    select
        'cheapest' as objective,
        *
    from windows
    qualify row_number() over (partition by region_id, season order by avg_price_per_mwh) = 1
    union all
    select
        'cleanest' as objective,
        *
    from windows
    qualify row_number() over (partition by region_id, season order by carbon_intensity_kg_per_mwh) = 1
    union all
    select
        'balanced' as objective,
        *
    from windows
    qualify row_number() over (partition by region_id, season order by clean_hours_score) = 1
)

select
    {{ var('index_fy') }} as fy,
    region_id,
    state,
    season,
    objective,
    start_hour,
    (start_hour + 3) % 24 as end_hour,
    lpad(start_hour::varchar, 2, '0') || ':00-' || lpad(((start_hour + 3) % 24)::varchar, 2, '0') || ':00'
        as window_label,
    avg_price_per_mwh,
    carbon_intensity_kg_per_mwh,
    clean_hours_score
from picked
