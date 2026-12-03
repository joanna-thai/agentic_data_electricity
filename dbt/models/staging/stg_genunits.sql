select
    snapshot_month,
    gensetid,
    try_cast(registeredcapacity as double) as registered_capacity_mw,
    try_cast(maxcapacity as double) as max_capacity_mw,
    nullif(trim(co2e_energy_source), '') as co2e_energy_source,
    try_cast(nullif(co2e_emissions_factor, '') as double) as co2e_factor_t_per_mwh,
    nullif(co2e_data_source, '') as co2e_data_source,
    gensettype as genset_type
from {{ source('nemweb', 'genunits') }}
