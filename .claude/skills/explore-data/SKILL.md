---
name: explore-data
description: Profile and explore the Clean Hours data - what tables exist, their grain, coverage, ranges and quirks. Use for /explore-data or questions like "what's in the warehouse?" or "how complete is SCADA for SA?".
---

# /explore-data [table or question]

1. `uv run bench status` for what is on disk (raw Parquet, months, rows).
2. Open `data/warehouse.duckdb` read-only:
   `uv run python -c "import duckdb; c=duckdb.connect('data/warehouse.duckdb', read_only=True); print(c.sql('...').df())"`
3. For the table asked about (default: `fct_region_interval`) report: grain, row count,
   time span, null share per key column, min/max/percentiles of numeric columns, and the
   distinct values of low-cardinality columns.
4. Always check against `docs/gotchas.md`: interval-ending timestamps, NEM time vs local
   time, intervention runs, negative prices, the yearly price cap, unfactored generation.
5. For time-series questions delegate deeper checks to the `timeseries-profiling-specialist` agent.

Answer with a short table and 2-4 bullet observations. Do not change any files.
