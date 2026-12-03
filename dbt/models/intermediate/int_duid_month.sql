-- One row per (month, DUID): region, dispatch type, fuel group and emission factor as
-- registered that month. Built from each month's own registration snapshot, so units that
-- are added, retired, re-fuelled or moved between DUIDs are tracked through time.
--
-- A DUID can map to several generating sets; we take the capacity-weighted emission factor
-- and the energy source of its largest set.
with gensets as (
    select
        d.snapshot_month,
        d.duid,
        g.co2e_energy_source,
        g.co2e_factor_t_per_mwh,
        coalesce(g.registered_capacity_mw, g.max_capacity_mw, 0) as capacity_mw
    from {{ ref('stg_dualloc') }} as d
    left join {{ ref('stg_genunits') }} as g
        on
            d.snapshot_month = g.snapshot_month
            and d.gensetid = g.gensetid
),

per_duid as (
    select
        snapshot_month,
        duid,
        arg_max(co2e_energy_source, capacity_mw) as co2e_energy_source,
        case
            when sum(capacity_mw) filter (where co2e_factor_t_per_mwh is not null) > 0
                then
                    sum(co2e_factor_t_per_mwh * capacity_mw) filter (where co2e_factor_t_per_mwh is not null)
                    / sum(capacity_mw) filter (where co2e_factor_t_per_mwh is not null)
            else max(co2e_factor_t_per_mwh)
        end as co2e_factor_t_per_mwh,
        sum(capacity_mw) as capacity_mw
    from gensets
    group by all
)

select
    dd.snapshot_month as month,
    dd.duid,
    dd.region_id,
    dd.station_id,
    dd.dispatch_type,
    dd.schedule_type,
    p.co2e_energy_source,
    coalesce(o.fuel_group, fm.fuel_group, 'unknown') as fuel_group,
    coalesce(o.is_renewable, fm.is_renewable, false) as is_renewable,
    coalesce(o.exclude_from_supply, false) as exclude_from_supply,
    p.capacity_mw,
    -- Registered factor first, then a reviewed per-DUID override, then the fuel's default.
    -- Unknown fuel stays NULL and is reported as coverage, never silently counted as zero.
    -- AEMO occasionally publishes an implausible factor (e.g. BARCALDN gas at 3.19 t/MWh for
    -- 2023-03 to 2024-09); anything above 1.6 t/MWh (brown coal is ~1.3) is rejected.
    coalesce(
        case when p.co2e_factor_t_per_mwh between 0 and 1.6 then p.co2e_factor_t_per_mwh end,
        o.co2e_factor_t_per_mwh,
        fm.default_factor_t_per_mwh
    ) as co2e_factor_t_per_mwh,
    p.co2e_factor_t_per_mwh is null or p.co2e_factor_t_per_mwh not between 0 and 1.6
        as is_factor_imputed,
    p.co2e_factor_t_per_mwh > 1.6 as is_factor_rejected
from {{ ref('stg_dudetail') }} as dd
left join per_duid as p
    on
        dd.snapshot_month = p.snapshot_month
        and dd.duid = p.duid
left join {{ ref('fuel_map') }} as fm
    on p.co2e_energy_source = fm.co2e_energy_source
left join {{ ref('duid_overrides') }} as o
    on dd.duid = o.duid
