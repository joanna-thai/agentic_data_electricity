---
name: backtest-strategy
description: Backtest a battery or EV charging strategy on 5-minute prices and report its dollar value against the existing strategies. Use for /backtest-strategy "<rule>" or "what is a battery worth in QLD?".
---

# /backtest-strategy [rule description]

1. Existing strategies: `lp_perfect`, `lp_forecast`, `lp_naive`, `night_rule`, `solar_soak`
   (`src/cleanhours/battery.py`). EV strategies are in `ev_backtest`.
2. A new time-of-day rule: add it to `RULES` as (charge_hours, discharge_hours) in local
   hours. Anything smarter (price thresholds, forecast-driven) gets its own branch in
   `backtest_region_year` and a test in `tests/test_battery.py`.
3. Try it on one region-year first:
   `uv run python -c "from cleanhours.battery import *; df=load_prices(); g=df[(df.region_id=='SA1')&(df.fy==2026)].reset_index(drop=True); print(backtest_region_year(g, Battery.from_config(), ['<name>']))"`
4. Then `uv run bench backtest` and compare in `outputs/battery_backtest.csv`.
5. Always state: $/year, region, FY, battery spec, and that it is wholesale arbitrage, not a
   retail bill saving. Perfect foresight is an upper bound.
Delegate formulation questions to the `optimisation-engineer` agent.
