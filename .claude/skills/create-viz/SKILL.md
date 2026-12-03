---
name: create-viz
description: Create or change a chart in the Clean Hours Plotly reports. Use for /create-viz or requests for a new heatmap, bar, line or table view.
---

# /create-viz <what to show>

1. Choose the form from the data's job: magnitude over hour x month -> heatmap; comparing
   strategies across states -> grouped bar; change over time -> line; one headline -> a number.
2. Add a function in `src/cleanhours/viz.py` that reads from `outputs/` (not the warehouse),
   so charts rebuild from committed files. Reuse `_style`, `_page`, `_fig_html`, `_table`.
3. Colour: `SERIES` in fixed order for categories, `PRICE_SCALE` (diverging at $0) for
   prices, `CARBON_SCALE` for intensity. One y-axis. Legend for 2+ series. Hover template
   with units. A table view under the chart.
4. Register it in `render_all()` and the nav in `_page()`.
5. `uv run bench viz`, serve `reports/` and look at it (label collisions, clipping, units).
Delegate design questions to the `data-viz-designer` agent.
