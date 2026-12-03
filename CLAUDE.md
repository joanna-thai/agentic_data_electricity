# Clean Hours - instructions for Claude

Analytics on AEMO 5-minute market data: when the grid is cheapest and cleanest, and what
that is worth to a household. Read `README.md` for the story and `docs/gotchas.md` before
touching time, price or emissions logic.

## Commands
- Setup: `uv sync` (or `/onboard`)
- Everything: `uv run bench all` (ingest -> dbt -> export -> forecast -> backtest -> spikes -> viz)
- Steps: `uv run bench ingest|status|build|export|forecast|backtest|viz`,
  `uv run bench spikes detect|classify|eval`, `uv run bench investigate-spike SA1 "2024-06-12 18:30"`
- Power BI model: `uv run python scripts/generate_pbip.py`
- Checks: `uv run ruff check src tests && uv run sqlfluff lint dbt/models && uv run pytest`
  (pytest builds the dbt project on a synthetic lake; no download needed)

## Layout
- `src/cleanhours/` - Python package and `bench` CLI
- `dbt/` - staging (views on Parquet) -> intermediate -> marts, with tests
- `data/raw/` - Parquet lake (git-ignored); `data/warehouse.duckdb` (git-ignored)
- `data/llm_cache/`, `data/eval/` - committed: Claude responses and the labelled test set
- `outputs/` - committed results (CSV); `reports/` - committed HTML; `powerbi/` - PBIP/TMDL

## Rules
- Never weaken a dbt test to make it pass. Explain the data, fix the model, or ask.
- Hour-of-day logic uses `interval_start`, never `interval_end`. Local hours for households.
- Carbon intensity is energy-weighted. Never average per-interval intensities.
- Battery dollars are "wholesale arbitrage", never "bill savings". Perfect foresight is an upper bound.
- Accuracy for the spike classifier is only quoted on labels with `label_status = reviewed`.
- Don't delete `data/raw` or `data/llm_cache` without asking.
- Before any number goes into README.md, have the `qa-auditor` agent check it.

## Agents and skills
Specialist agents live in `.claude/agents/` (domain expert, ingestion, profiling, analytics
engineering, SQL performance, forecasting, optimisation, spike investigation, viz, Power BI,
QA). Skills live in `.claude/skills/`: `/onboard`, `/explore-data`, `/write-query`, `/analyze`,
`/create-viz`, `/build-dashboard`, `/validate`, `/forecast`, `/backtest-strategy`,
`/investigate-spike`.
