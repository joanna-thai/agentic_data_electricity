---
name: onboard
description: One-command setup for a new clone of Clean Hours - install, check tools, pull a sample month or the full window, build dbt, and render the reports. Use when someone runs /onboard or asks how to get started.
---

# /onboard

Get a fresh clone to a working pipeline. Ask once whether they want the **sample** (one
month, ~1 minute) or the **full** window (FY23-FY26, ~200M rows, ~6 minutes, ~0.5 GB).

1. Check tools: `uv --version` (install from https://docs.astral.sh/uv/ if missing), `git`.
2. `uv sync` (creates `.venv`, installs Python 3.12, DuckDB, dbt-duckdb, etc.).
3. Data:
   - sample: `uv run bench ingest --start 2024-06 --end 2024-06`
   - full: `uv run bench ingest --workers 6` (run in the background; it is resumable)
4. `uv run bench status` and show the table.
5. `uv run bench build` (dbt seed + run + test). With the sample month only, the
   `assert_complete_5min_series` test still passes; forecasting needs >= 8 days of history and
   the battery backtest works on any span.
6. If full data: `uv run bench export && uv run bench forecast && uv run bench backtest && uv run bench spikes detect && uv run bench spikes classify && uv run bench viz`.
   Without `ANTHROPIC_API_KEY`, `spikes classify` uses the committed cache and the rules fallback.
7. Point them at `reports/index.html` (serve with `python3 -m http.server --directory reports`),
   `README.md` and `docs/gotchas.md`. Mention `bench --help`.

Report what ran, what was skipped, and any failing step with its error.
