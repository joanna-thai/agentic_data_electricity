---
name: validate
description: Run every quality gate - lint, unit tests, dbt tests, output consistency and claim checks. Use for /validate, before committing, or before publishing numbers.
---

# /validate

Run in order and stop at the first hard failure:

1. `uv run ruff check src tests` and `uv run ruff format --check src tests`
2. `uv run sqlfluff lint dbt/models`
3. `uv run pytest`
4. `uv run bench build` (all dbt tests; the coverage test is warn-only)
5. Output consistency: every CSV in `outputs/` is non-empty; `battery_backtest.csv` has 5 regions
   x 4 FYs; `forecast_metrics.csv` has an `ALL` row per model; `spike_explanations.csv` has 50 rows.
6. Claims: ask the `qa-auditor` agent to check every number in README.md against `outputs/`.

Report a pass/fail table with the failing output for anything red.
