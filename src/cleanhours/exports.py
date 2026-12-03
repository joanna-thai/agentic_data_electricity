"""Export small mart tables to ``outputs/`` as CSV.

These files are committed, so the README numbers, the Power BI model and the charts can
all be reproduced from the repo alone, without re-downloading 200M rows.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from .config import paths

EXPORTS = {
    "clean_hours_index": "select * from fct_clean_hours_index order by region_id, season, local_hour",
    "charging_windows": "select * from fct_charging_windows order by region_id, season, objective",
    "clean_hours_heatmap": (
        "select * from fct_clean_hours_heatmap order by region_id, fy, local_month, local_hour"
    ),
    "price_events": "select * from fct_price_events order by severity_mwh_dollars desc",
    "region_daily": """
        select region_id, local_date, any_value(fy) as fy, any_value(season) as season,
               avg(price_per_mwh) as avg_price_per_mwh, max(price_per_mwh) as max_price_per_mwh,
               avg(case when is_negative_price then 1.0 else 0.0 end) as share_negative_price,
               1000 * sum(emissions_t_per_h) / nullif(sum(generation_mw - unfactored_mw), 0)
                   as carbon_intensity_kg_per_mwh,
               sum(renewable_mw) / nullif(sum(generation_mw), 0) as renewable_share,
               avg(demand_mw) as avg_demand_mw,
               sum(generation_mw) * 5 / 60 / 1000 as generation_gwh
        from fct_region_interval group by region_id, local_date order by region_id, local_date
    """,
    "fuel_mix_fy": """
        select region_id, fy,
               sum(coal_mw) / 12 / 1000 as coal_gwh, sum(gas_mw) / 12 / 1000 as gas_gwh,
               sum(hydro_mw) / 12 / 1000 as hydro_gwh, sum(wind_mw) / 12 / 1000 as wind_gwh,
               sum(solar_mw) / 12 / 1000 as solar_gwh, sum(battery_mw) / 12 / 1000 as battery_gwh,
               sum(generation_mw) / 12 / 1000 as total_gwh
        from fct_region_interval group by region_id, fy order by region_id, fy
    """,
}


def export_marts() -> list[Path]:
    out = paths().outputs
    out.mkdir(exist_ok=True)
    con = duckdb.connect(str(paths().warehouse), read_only=True)
    written = []
    for name, sql in EXPORTS.items():
        p = out / f"{name}.csv"
        con.sql(sql).df().to_csv(p, index=False, float_format="%.4f")
        written.append(p)
    con.close()
    return written
