# Gotchas

Most of the quality in this project is in handling these. Each entry says what the trap is,
what goes wrong if you miss it, and where the project handles it.

## Time

| Trap | What goes wrong | Where it's handled |
|---|---|---|
| AEMO timestamps are **interval-ending**. `SETTLEMENTDATE 00:05` covers 00:00-00:05. | Every hour-of-day result shifts by one interval; midnight lands in the wrong day. | `interval_start = interval_end - 5 min` in `stg_dispatch_price`; all hour logic uses the start. |
| The market runs on **NEM time, UTC+10 all year**. No daylight saving. | Mixing NEM and local clocks moves the solar peak by an hour in summer. | `fct_region_interval.local_start` converts per state with `timezone()`. |
| Households use **local clock time**, and **SA is UTC+9:30** (+10:30 in summer). | SA "hours" straddle NEM half-hours; an SA clean-hours table on NEM time is 30-90 min off. | Local hours are computed from 5-minute data, so half-hour offsets are exact. Tested in `tests/test_dbt_fixture.py`. |
| **QLD has no daylight saving**; NSW/VIC/TAS/SA do. | A single "AEST/AEDT" conversion is wrong for QLD half the year. | Per-region IANA zone in `dbt/seeds/dim_region.csv`. |
| **Financial year** labels. | The first 30 NEM-time minutes of the window (1 Jul 2022) fall on 30 June local time in SA, so FY on local time creates a stray 6-interval "FY2022". | FY follows NEM time; hours follow local time. |
| **5-minute settlement started 1 Oct 2021**; before that, 30-minute settlement. | Mixing regimes biases volatility and battery value. | The window starts 2022-07, all 5-minute. |

## Prices

| Trap | What goes wrong | Where it's handled |
|---|---|---|
| **Intervention pricing.** When AEMO intervenes, dispatch runs twice. | Duplicate intervals; using the physical run's price (`INTERVENTION = 1`) is wrong. | `stg_dispatch_price` keeps `INTERVENTION = 0`; `stg_region_sum` keeps the physical run for demand. |
| The **market price cap changes every 1 July** ($15,500 FY23, $16,600 FY24, $17,500 FY25, $20,300 FY26). | A fixed cap mislabels "hit the cap" events and fails range checks. | `stg_price_thresholds` joined with an ASOF join; `assert_price_within_market_limits.sql`. |
| **Negative prices are normal now**: in FY2026 spring, 75-86% of 10:00-15:00 (local) intervals were negative in NSW, QLD, VIC and SA (18% in TAS). | Log scales break; "cheapest hour" can mean being paid to consume. | Diverging colour scale centred on $0; negative share reported. |
| A few cap-price intervals dominate averages. | Means mislead; forecast MAE is driven by unforecastable trips. | Medians alongside means; forecast MAE also reported on hours below $300. |

## Generators and emissions

| Trap | What goes wrong | Where it's handled |
|---|---|---|
| Units are **added, retired, renamed and re-mapped** over time. | A static DUID-to-fuel map mislabels output from years ago. | `int_duid_month` uses each month's own registration snapshot (`GENUNITS`, `DUALLOC`, `DUDETAILSUMMARY`). |
| Some units have a **blank energy source** (Portland wind farm, Shoalhaven and West Kiewa hydro, two sugar mills). | Their output counts as "unknown" and drops out of intensity. | `dbt/seeds/duid_overrides.csv`, each with a reason. |
| **Basslink is registered as DUIDs** (`BLNKVIC`, `BLNKTAS`), and AEMO has **dummy units** (`DG_*`). | Interconnector flow double-counts as generation. | Flagged `exclude_from_supply` in the overrides seed. |
| AEMO published an **implausible factor**: Barcaldine gas at 3.19 t CO2e/MWh for 2023-03 to 2024-09. | Inflates QLD intensity at times. | Factors above 1.6 t/MWh are rejected and replaced by the fuel default; flagged `is_factor_rejected`. |
| **Batteries charging** show negative SCADA on bidirectional units. | Netting it off generation understates supply. | Generation uses `greatest(output, 0)`; charging kept as `storage_charging_mw`. |
| **Rooftop PV** is behind the meter and not in SCADA. | Midday intensity reads high in states with lots of rooftop solar and coal (VIC). | Stated next to every carbon chart. Intensity = in-state grid-scale generation; imports excluded. |
| The CDEII files exist (`/Reports/CURRENT/CDEII/`) but only as a rolling current feed. | No history for older years. | The same factors ship in each month's `GENUNITS` snapshot (`CO2E_EMISSIONS_FACTOR`), which gives history. |

## Files and formats

| Trap | What goes wrong | Where it's handled |
|---|---|---|
| **MMS CSV is multi-section** (C/I/D rows), and a table's columns change between versions. | Positional parsing silently shifts columns. | `mms_csv.py` names each section's columns from its own `I` row. |
| Archive **file names changed in Aug 2024** (`PUBLIC_DVD_X_...zip` -> `PUBLIC_ARCHIVE#X#FILE01#...zip`, big tables split into parts). | Hard-coded URLs 404 from FY25 on. | `nemweb.table_files` matches the directory listing against both patterns. |
| **Market notices left the monthly archive after 2024-07**; NEMWEB `CURRENT` keeps only about two months. | No notices for FY25-FY26 events. | The spike explainer covers FY23-FY24; `/investigate-spike` says when notices are unavailable. |
| Notice `REASON` text is **base64-encoded** and contains quoted newlines. | Garbage text; DuckDB's parallel reader splits rows. | `stg_market_notices` decodes; notices parse single-threaded. |
| DuckDB's **parallel CSV reader** refused one 360 MB SCADA month (2026-03). | That month silently missing. | `read_sections` retries single-threaded; ingest reports per-partition errors and exits non-zero. |
