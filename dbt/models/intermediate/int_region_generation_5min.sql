-- Grid-scale generation and emissions by region, fuel group and 5-minute interval.
-- This is the one full scan of the ~200M-row SCADA table. The join key includes `month`,
-- the hive partition column, so each SCADA file only meets its own registration snapshot.
--
-- Only units registered as GENERATOR or BIDIRECTIONAL count as supply. Negative SCADA on a
-- bidirectional battery is charging: it is kept separately, not netted off generation.
select
    s.interval_end,
    m.region_id,
    m.fuel_group,
    m.is_renewable,
    sum(greatest(s.output_mw, 0)) as generation_mw,
    sum(greatest(s.output_mw, 0) * m.co2e_factor_t_per_mwh) as emissions_t_per_h,
    coalesce(sum(greatest(s.output_mw, 0)) filter (where m.co2e_factor_t_per_mwh is null), 0)
        as unfactored_mw,
    sum(least(s.output_mw, 0)) as storage_charging_mw,
    count(distinct s.duid) as n_units
from {{ ref('stg_unit_scada') }} as s
inner join {{ ref('int_duid_month') }} as m
    on
        s.month = m.month
        and s.duid = m.duid
where
    m.dispatch_type in ('GENERATOR', 'BIDIRECTIONAL')
    and not m.exclude_from_supply
group by all
