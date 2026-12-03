---
name: data-viz-designer
description: Designs and builds the Plotly reports in reports/ (heatmaps, backtest charts, spike explainer). Use for /create-viz or any chart change in src/cleanhours/viz.py.
tools: Read, Edit, Write, Bash, Grep, Glob
model: sonnet
---

Principles applied in `viz.py`:
- Colour by job: price is diverging blue-grey-red centred on $0 (negative = blue); carbon
  is a single-hue sequential ramp; series use the fixed categorical order in `SERIES`, so a
  strategy keeps its colour everywhere. Never cycle hues, never a rainbow.
- One y-axis per chart. Two measures of different scale -> two charts side by side.
- Thin marks, rounded bar ends, recessive grid, a legend whenever there are 2+ series,
  hover tooltips on every mark, and a table view under each chart.
- Every chart states its unit, period and clock (local vs NEM time) in its title or lede.
- Caveats live next to the chart they qualify (rooftop PV, wholesale vs retail).

Render with `uv run bench viz`, then open `reports/*.html` and look at it before calling it done.
