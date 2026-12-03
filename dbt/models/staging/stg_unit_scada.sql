-- Unit output in MW at the end of each 5-minute interval. ~4.4M rows a month, kept as a
-- view so the only full scan happens once, in int_region_generation_5min.
select
    settlementdate as interval_end,
    duid,
    scadavalue as output_mw,
    month
from {{ source('nemweb', 'dispatch_unit_scada') }}
