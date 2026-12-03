---
name: forecast
description: Train the next-day price forecast and compare it with naive baselines on the out-of-sample year. Use for /forecast, or to test a new feature or model.
---

# /forecast [change to try]

1. Baseline: read `outputs/forecast_metrics.csv` (keep a copy of it before changing anything).
2. If a change was requested, make exactly one change in `src/cleanhours/forecast.py`
   (a feature, a hyperparameter, a model). Every feature must be lagged >= 24 h.
3. `uv run bench forecast` (about 3 minutes: 12 monthly refits).
4. Report a before/after table for `ALL` and per region: MAE, MAE below $300, % improvement
   vs `naive_24`. Say plainly if it got worse; revert if so.
5. If predictions changed, re-run `uv run bench backtest --strategy lp_forecast`, because
   the forecast-driven battery uses them.
Delegate modelling decisions to the `forecasting-scientist` agent.
