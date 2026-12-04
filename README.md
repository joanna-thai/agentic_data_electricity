# Clean Hours

**When is Australia's electricity grid cheapest and cleanest, and what's that worth to a household?**

An analytics system, built and run by AI agents, that turns **200 million rows** of AEMO
data (199 million of them 5-minute records) from Australia's National Electricity Market
(NEM) into practical "clean hours" advice, a backtested home-battery strategy, a next-day
price forecast, and an LLM step that explains the biggest price spikes (wired up; its
results are pending an API run, see Quick start).

Four Australian financial years (FY2023-FY2026, 1 Jul 2022 to 30 Jun 2026), all five market
regions (NSW, QLD, VIC, SA, TAS), pulled straight from AEMO's public NEMWEB archive. No API
keys are needed to rebuild any of it.

![NSW heatmap of average wholesale price and carbon intensity by hour and month, FY2026: midday is both the cheapest and the cleanest time](docs/img/clean_hours_nsw.png)

*NSW, FY2026: the solar middle of the day is both the cheapest and the cleanest time to use
power. The 5-9 pm peak is the dearest, and overnight, when coal carries the load, is the
dirtiest. All five states, interactively:
`reports/clean_hours.html`.*

## Headline results

<!-- RESULTS:START -->
Data: **200,196,578 rows** ingested from AEMO NEMWEB (FY2023-FY2026).

**Clean Hours, FY2026: best 3-hour window to charge (blend of cheap and clean, local time)**

| State | Summer | Autumn | Winter | Spring |
|---|---|---|---|---|
| NSW | 10:00-13:00 ($22, 395 kg) | 11:00-14:00 ($38, 463 kg) | 11:00-14:00 ($45, 497 kg) | 09:00-12:00 ($16, 359 kg) |
| QLD | 10:00-13:00 ($16, 510 kg) | 09:00-12:00 ($24, 484 kg) | 10:00-13:00 ($12, 549 kg) | 11:00-14:00 (-$10, 563 kg) |
| VIC | 10:00-13:00 (-$4, 712 kg) | 12:00-15:00 ($19, 750 kg) | 11:00-14:00 ($41, 724 kg) | 10:00-13:00 (-$7, 622 kg) |
| SA | 11:00-14:00 (-$24, 68 kg) | 10:00-13:00 ($27, 97 kg) | 11:00-14:00 ($41, 92 kg) | 12:00-15:00 (-$20, 65 kg) |
| TAS | 13:00-16:00 ($68, 0 kg) | 02:00-05:00 ($89, 1 kg) | 21:00-00:00 ($103, 22 kg) | 13:00-16:00 ($12, 0 kg) |

Each cell: window, average $/MWh, kg CO2e/MWh. Full table: `outputs/charging_windows.csv`.

**13.5 kWh home battery, wholesale arbitrage, FY2026 ($ a year)**

| State | LP, perfect foresight (ceiling) | LP on GBM forecast | LP on yesterday's prices | Rule: midday charge | Rule: night charge |
|---|---|---|---|---|---|
| NSW | $872 | $496 | $323 | $410 | $145 |
| QLD | $663 | $530 | $420 | $530 | $175 |
| VIC | $640 | $434 | $257 | $347 | $108 |
| SA | $1,519 | $803 | $341 | $538 | $168 |
| TAS | $329 | $93 | $49 | $108 | $67 |
| **Mean** | **$805** | **$471** | $278 | $387 | $133 |

5 kW, 90% round trip, at most one cycle a day. Not a retail bill saving (see below).

**EV, 10 kWh a day:** charging in the cheapest overnight slots (picked with hindsight, so an upper bound) instead of on plug-in at 6 pm saves $249 a year at wholesale prices on average across states (FY2026). Cheapest is not cleanest: kg CO2e a year changes by NSW +203, VIC +178, QLD +136; SA -219. `outputs/ev_backtest.csv` also has the cleanest-slot strategy.

**Next-day price forecast, FY2026 out of sample:** MAE $34.18/MWh vs $44.80 for "same hour yesterday", **23.7% better** (26.0% on hours under $300).

**Spike explainer:** 50 events classified by `rules-v1`: lack of reserve 29, network constraint 17, generator outage 3, other 1.

```
Labels with status 'draft': 50 events
  pipeline             accuracy  22.0%  (classifier: rules-v1)
  rules-v1 baseline    accuracy  22.0%  (classifier: rules-v1)
```
<!-- RESULTS:END -->

## Three deliverables

1. **Clean Hours heatmap** (`reports/clean_hours.html`): hour x month x state, price and
   carbon intensity side by side, on each state's own clock. Backed by
   `outputs/clean_hours_index.csv` (state x season x hour) and `outputs/charging_windows.csv`
   (best 3-hour windows: "when should I charge my EV in SA?").
2. **Battery and EV backtest** (`reports/battery.html`): dollar value of an LP-optimised
   13.5 kWh battery against simple rules, plus the cost and emissions of EV charging
   strategies. Wholesale arbitrage is **not** a retail bill saving: households on flat or
   time-of-use tariffs never see these prices. Only a wholesale pass-through tariff, or a
   virtual power plant that shares its margin, gets near them.
3. **Spike explainer** (`reports/spikes.html`): the 50 most severe price events in
   FY2023-FY2024, each with an evidence packet, a classified cause, an explanation and the
   AEMO market notice IDs it rests on.

## How it works

```
NEMWEB MMSDM archive (monthly zips, multi-section CSV)
  -> bench ingest          month-partitioned Parquet, 200M rows, ~0.5 GB, resumable
  -> dbt (DuckDB)          staging views on Parquet -> DUID-by-month dimension ->
                           5-minute regional fact -> Clean Hours marts, price events  (28 tests)
  -> bench forecast        next-day hourly price, gradient boosting vs naive baselines
  -> bench backtest        battery LP (HiGHS) + rules, EV charging, sensitivity
  -> bench spikes          evidence packets -> Claude (structured output, cached; rules fallback) -> eval
  -> bench viz / powerbi   Plotly reports, Power BI project as text (PBIP/TMDL)
```

| Layer | Tools |
|---|---|
| Environment | uv, Python 3.12, dev container, GitHub Actions CI |
| Storage and SQL | Parquet partitioned by month, DuckDB, dbt-duckdb, sqlfluff |
| Modelling | scikit-learn HistGradientBoosting (MAE loss), scipy `linprog` (HiGHS) |
| LLM | Anthropic SDK, `claude-haiku-5-5`, `messages.parse` with a Pydantic schema, JSON cache |
| BI | Plotly HTML reports, Power BI PBIP with a TMDL semantic model |
| Quality | ruff, pytest (incl. a full dbt build on a synthetic lake), dbt data tests |

### Data (Australian, free, no key)

| Source | Use |
|---|---|
| AEMO MMSDM archive: `DISPATCHPRICE`, `DISPATCHREGIONSUM` | 5-minute regional prices and demand |
| AEMO MMSDM archive: `DISPATCH_UNIT_SCADA` | 5-minute output of every generating unit (195M rows) |
| AEMO MMSDM archive: `GENUNITS`, `DUALLOC`, `DUDETAILSUMMARY` (one snapshot per month) | Unit to fuel, region, capacity and CO2e emission factor, tracked over time |
| AEMO MMSDM archive: `MARKET_PRICE_THRESHOLDS` | The market price cap and floor for each financial year |
| AEMO MMSDM archive: `MARKETNOTICEDATA` | Market notice text, the input the LLM reads (archived to 2024-07; ingested FY2023-FY2024) |

The carbon-intensity (CDEII) files the brief asked about do exist (`/Reports/CURRENT/CDEII/`)
but only as a rolling current feed. The same factors ship in every monthly `GENUNITS`
snapshot, which gives history, so that is what the pipeline uses.

## Quick start

```bash
uv sync
```

```bash
uv run bench all
```

Or step by step: `bench ingest`, `bench build`, `bench export`, `bench forecast`,
`bench backtest`, `bench spikes detect|classify|eval`, `bench viz`, `bench powerbi`.
`bench status` shows what is on disk. For a one-month sample, run
`uv run bench ingest --start 2024-06 --end 2024-06` first. In Claude Code, `/onboard` does
the setup for you.

The spike classifier calls Claude only when `ANTHROPIC_API_KEY` is set and no cached answer
exists for that event. Cached answers in `data/llm_cache/` are meant to be committed so the
project runs end to end without a key; anything uncached falls back to a transparent
rule-based classifier, and every row says which classifier produced it.

**Current state:** the cache is empty, so the committed spike results come from the
`rules-v1` fallback and the Claude path has not been evaluated yet. To produce it, run
`uv run bench spikes classify` and `uv run bench spikes eval` with a key set, then commit
`data/llm_cache/` and `outputs/`.

## Gotchas this project handles

The full list, with where each is handled, is in [docs/gotchas.md](docs/gotchas.md). The
headline ones:

- **Time:** timestamps are interval-ending, in NEM time (UTC+10 all year); households live
  on local time with daylight saving (except QLD), and SA is on a half-hour offset.
- **Prices:** intervention runs duplicate intervals; the price cap changes every 1 July;
  negative prices are now the norm at spring middays.
- **Generators:** units come and go and change fuel mapping, so the fuel and emission-factor
  join uses each month's own registration snapshot. Basslink is registered as "generators"
  and is excluded. AEMO published one implausible emission factor (3.19 t/MWh), which is
  rejected.
- **Files:** AEMO renamed its archive files in August 2024, and stopped archiving market
  notices after July 2024.

## Agent team

The project is built and maintained by specialist Claude Code subagents
(`.claude/agents/`) and skills (`.claude/skills/`).

| Subagent | Specialism |
|---|---|
| `energy-market-domain-expert` | Market rules: settlement, price cap and floor, LOR, interventions, interconnectors |
| `nemweb-ingestion-engineer` | Archive crawling, the multi-section CSV format, safe re-runs, file-name changes |
| `timeseries-profiling-specialist` | Gaps, duplicates, settlement regimes, time-zone traps |
| `analytics-engineer` | dbt models and tests |
| `sql-performance-specialist` | Partition pruning, query plans, Parquet layout |
| `forecasting-scientist` | Models, rolling-origin backtests, baselines |
| `optimisation-engineer` | Battery LP, constraints, sensitivity |
| `market-event-investigator` | Evidence packets, the Claude classifier, the labelled test set |
| `data-viz-designer` | Plotly reports |
| `powerbi-developer` | PBIP/TMDL model and report |
| `qa-auditor` (read-only) | Units, period alignment, and that claims match the numbers |

Skills: `/onboard`, `/explore-data`, `/write-query`, `/analyze`, `/create-viz`,
`/build-dashboard`, `/validate`, `/forecast`, `/backtest-strategy`,
`/investigate-spike <region> <datetime>`.

## Limits, stated plainly

- Carbon intensity covers grid-scale generation inside each state. It leaves out rooftop
  solar (behind the meter, not in SCADA) and imports from other states.
- Battery values are wholesale arbitrage at the regional price. Perfect foresight is an
  upper bound, not a forecast of earnings.
- The day-ahead forecast uses data to midnight before the target day; real day-ahead
  bidding closes earlier.
- Spike labels in `data/eval/spike_labels.csv` are drafts written by a separate agent from
  the evidence alone (`label_status = draft`). They need a human review before any accuracy
  figure is quoted as "hand-labelled".
