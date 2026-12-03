---
name: write-query
description: Write a correct, fast DuckDB SQL query against the Clean Hours warehouse or Parquet lake. Use for /write-query or any ad hoc question that needs SQL.
---

# /write-query <question>

1. Pick the smallest model that answers it:
   - hourly/daily questions -> `fct_region_hourly`, or `outputs/region_daily.csv`
   - 5-minute detail -> `fct_region_interval`
   - per-unit questions -> `stg_unit_scada` joined to `int_duid_month` on (month, duid);
     ALWAYS filter `month` so DuckDB prunes Parquet files.
2. Apply the house rules:
   - hour of day: use `local_hour` (household) or `hour(interval_start)` (NEM clock). Never
     `hour(interval_end)`.
   - carbon intensity: `1000 * sum(emissions_t_per_h) / sum(generation_mw - unfactored_mw)`.
   - energy: MW x 5/60 = MWh per interval.
   - price averages are time-weighted means of 5-minute prices unless asked for load-weighted.
3. Run it read-only, show the SQL and the first rows, and state units and period.
4. If it is slow (> 10 s), hand it to the `sql-performance-specialist` agent.
