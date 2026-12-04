"""Plotly reports, written to ``reports/`` as self-contained HTML (Plotly from CDN).

Colour follows the job: price uses a diverging blue-grey-red scale centred on $0/MWh
(negative prices are blue), carbon intensity a single-hue sequential ramp, and series use
the fixed categorical order below, so a strategy keeps its colour on every chart.
"""

from __future__ import annotations

import html
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .config import paths

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
# Price colours are clipped to [PRICE_MIN, PRICE_MAX] with white at $0. Plotly ignores zmid
# once zmin/zmax are set, so the neutral point is placed in the scale itself.
PRICE_MIN, PRICE_MAX = -150, 250
_P0 = -PRICE_MIN / (PRICE_MAX - PRICE_MIN)
PRICE_SCALE = [
    [0.0, "#1b64be"],
    [_P0 / 2, "#84b9f3"],
    [_P0, "#efefef"],
    [(_P0 + 1) / 2, "#f18a59"],
    [1.0, "#b8322f"],
]
CARBON_SCALE = [[0.0, "#fff1e8"], [0.35, "#f9b88f"], [0.7, "#e76624"], [1.0, "#7a2e0b"]]
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
STATES = {"NSW1": "NSW", "QLD1": "QLD", "VIC1": "VIC", "SA1": "SA", "TAS1": "TAS"}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
STRATEGY_LABELS = {
    "lp_perfect": "LP, perfect foresight",
    "lp_forecast": "LP, GBM forecast",
    "lp_naive": "LP, yesterday's prices",
    "night_rule": "Rule: charge at night",
    "solar_soak": "Rule: charge at midday",
}


def _style(fig: go.Figure, title: str, subtitle: str = "", height: int = 460) -> go.Figure:
    fig.update_layout(
        title={
            "text": f"{title}<br><span style='font-size:13px;color:{INK2}'>{subtitle}</span>",
            "x": 0,
            "xanchor": "left",
        },
        font={"family": FONT, "color": INK, "size": 13},
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        height=height,
        margin={"l": 60, "r": 30, "t": 90, "b": 50},
        legend={"orientation": "h", "y": -0.18, "x": 0, "font": {"color": INK2}},
        hoverlabel={"bgcolor": "#ffffff", "font": {"family": FONT, "color": INK}},
        bargap=0.25,
        bargroupgap=0.08,
    )
    fig.update_xaxes(
        showgrid=False, linecolor=AXIS, tickfont={"color": INK2}, title_font={"color": INK2}
    )
    fig.update_yaxes(
        gridcolor=GRID,
        zerolinecolor=AXIS,
        linecolor=AXIS,
        tickfont={"color": INK2},
        title_font={"color": INK2},
    )
    return fig


def _page(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  body {{ font-family: {FONT}; color: {INK}; background: #f9f9f9; margin: 0; }}
  main {{ max-width: 1100px; margin: 0 auto; padding: 24px 16px 64px; }}
  h1 {{ font-size: 26px; margin: 8px 0 4px; }} p.lede {{ color: {INK2}; margin-top: 0; }}
  .card {{ background: #fff; border: 1px solid rgba(11,11,11,0.10); border-radius: 10px;
          padding: 12px 16px; margin: 16px 0; overflow-x: auto; }}
  table {{ border-collapse: collapse; font-size: 13px; width: 100%; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #e7e7e7; vertical-align: top; }}
  th {{ color: {INK2}; font-weight: 600; }} td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  a {{ color: #1b64be; }} nav a {{ margin-right: 14px; }}
  .note {{ color: {INK2}; font-size: 13px; }}
</style></head><body><main>
<nav><a href="index.html">Overview</a><a href="clean_hours.html">Clean Hours</a>
<a href="battery.html">Battery &amp; EV</a><a href="forecast.html">Forecast</a>
<a href="spikes.html">Spikes</a></nav>
{body}
</main></body></html>"""


def _fig_html(fig: go.Figure, first: bool = False) -> str:
    return (
        '<div class="card">'
        + fig.to_html(
            full_html=False,
            include_plotlyjs="cdn" if first else False,
            config={"displaylogo": False, "responsive": True},
        )
        + "</div>"
    )


def _table(df: pd.DataFrame, num_cols: set[str] | None = None) -> str:
    num_cols = num_cols or set()
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    rows = []
    for r in df.itertuples(index=False):
        cells = []
        for c, v in zip(df.columns, r, strict=True):
            cls = ' class="num"' if c in num_cols else ""
            cells.append(f"<td{cls}>{html.escape(str(v))}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f'<div class="card"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


# --------------------------------------------------------------------------------------


def clean_hours_page(out: Path) -> Path:
    hm = pd.read_csv(paths().outputs / "clean_hours_heatmap.csv")
    fy = int(hm["fy"].max())
    hm = hm[hm["fy"] == fy]
    fig = make_subplots(
        rows=1,
        cols=2,
        horizontal_spacing=0.12,
        subplot_titles=("Average price ($/MWh)", "Carbon intensity (kg CO₂e/MWh)"),
    )
    regions = list(STATES)
    for i, reg in enumerate(regions):
        d = hm[hm["region_id"] == reg]
        price = d.pivot(index="local_month", columns="local_hour", values="avg_price_per_mwh")
        carbon = d.pivot(
            index="local_month", columns="local_hour", values="carbon_intensity_kg_per_mwh"
        )
        vis = i == regions.index("SA1")
        fig.add_trace(
            go.Heatmap(
                z=price.values,
                x=list(price.columns),
                y=[MONTHS[m - 1] for m in price.index],
                colorscale=PRICE_SCALE,
                zmin=PRICE_MIN,
                zmax=PRICE_MAX,
                xgap=1,
                ygap=1,
                colorbar={"x": 0.44, "len": 0.9, "title": {"text": "$/MWh", "side": "top"}},
                hovertemplate="%{y}, %{x}:00 local<br>avg price $%{z:.0f}/MWh<extra></extra>",
                visible=vis,
                name=f"{STATES[reg]} price",
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Heatmap(
                z=carbon.values,
                x=list(carbon.columns),
                y=[MONTHS[m - 1] for m in carbon.index],
                colorscale=CARBON_SCALE,
                xgap=1,
                ygap=1,
                colorbar={"x": 1.0, "len": 0.9, "title": {"text": "kg/MWh", "side": "top"}},
                hovertemplate="%{y}, %{x}:00 local<br>%{z:.0f} kg CO₂e/MWh<extra></extra>",
                visible=vis,
                name=f"{STATES[reg]} carbon",
            ),
            row=1,
            col=2,
        )
    buttons = []
    for i, reg in enumerate(regions):
        vis = [False] * (2 * len(regions))
        vis[2 * i] = vis[2 * i + 1] = True
        buttons.append({"label": STATES[reg], "method": "update", "args": [{"visible": vis}]})
    fig.update_layout(
        updatemenus=[
            {
                "buttons": buttons,
                "type": "buttons",
                "direction": "right",
                "x": 0,
                "y": 1.2,
                "xanchor": "left",
                "active": regions.index("SA1"),
                "showactive": True,
                "bgcolor": "#ffffff",
                "bordercolor": AXIS,
                "font": {"color": INK},
            }
        ]
    )
    _style(fig, f"Clean Hours heatmap, FY{fy}", height=560)
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
    fig.update_xaxes(title_text="Local hour (start of hour)", dtick=3)
    fig.update_layout(margin={"t": 140})

    cw = pd.read_csv(paths().outputs / "charging_windows.csv")
    cw = cw[cw["objective"].isin(["cheapest", "cleanest"])].copy()
    cw["state"] = cw["region_id"].map(STATES)
    piv = cw.pivot_table(
        index=["state", "season"],
        columns="objective",
        values=["window_label", "avg_price_per_mwh", "carbon_intensity_kg_per_mwh"],
        aggfunc="first",
    )
    rows = []
    order = {"Summer": 0, "Autumn": 1, "Winter": 2, "Spring": 3}
    for (state, season), r in sorted(piv.iterrows(), key=lambda kv: (kv[0][0], order[kv[0][1]])):
        rows.append(
            {
                "State": state,
                "Season": season,
                "Cheapest 3 h": r[("window_label", "cheapest")],
                "Avg $/MWh": f"{r[('avg_price_per_mwh', 'cheapest')]:.0f}",
                "Cleanest 3 h": r[("window_label", "cleanest")],
                "kg CO₂e/MWh": f"{r[('carbon_intensity_kg_per_mwh', 'cleanest')]:.0f}",
            }
        )
    body = (
        f"<h1>When is the grid cheapest and cleanest?</h1>"
        f"<p class='lede'>FY{fy} (1 Jul {fy - 1} to 30 Jun {fy}), 5-minute AEMO data. Hour of day "
        "on each state's local clock (x) by month (y). Pick a state with the buttons. The price "
        "scale is clipped at -$150 and $250; blue means negative prices.</p>"
        + _fig_html(fig, first=True)
        + "<h2>Best 3-hour charging windows</h2>"
        + _table(pd.DataFrame(rows), {"Avg $/MWh", "kg CO₂e/MWh"})
        + "<p class='note'>Carbon intensity counts grid-scale generation inside each state. "
        "It leaves out rooftop solar and imports from other states, so it reads high in "
        "the middle of the day in states with lots of rooftop solar and coal "
        "(VIC especially).</p>"
    )
    p = out / "clean_hours.html"
    p.write_text(_page("Clean Hours heatmap", body))
    return p


def battery_page(out: Path) -> Path:
    bt = pd.read_csv(paths().outputs / "battery_backtest.csv")
    fy = int(bt["fy"].max())
    cur = bt[bt["fy"] == fy]
    fig = go.Figure()
    for i, (s, label) in enumerate(STRATEGY_LABELS.items()):
        d = cur[cur["strategy"] == s].set_index("region_id").reindex(list(STATES))
        if d["revenue_aud"].isna().all():
            continue
        fig.add_bar(
            x=[STATES[r] for r in d.index],
            y=d["revenue_aud"],
            name=label,
            marker={"color": SERIES[i], "line": {"width": 0}, "cornerradius": 4},
            hovertemplate=f"{label}<br>%{{x}}: $%{{y:,.0f}} a year<extra></extra>",
        )
    _style(
        fig,
        f"What a 13.5 kWh home battery earns in wholesale arbitrage, FY{fy}",
        "5 kW, 90% round trip, at most one cycle a day. Dollars a year at the regional 5-minute price.",
    )
    fig.update_yaxes(title_text="$ per year", tickprefix="$")

    fig2 = go.Figure()
    fys = sorted(bt["fy"].unique())
    for i, f in enumerate(fys):
        d = (
            bt[(bt["fy"] == f) & (bt["strategy"] == "lp_perfect")]
            .set_index("region_id")
            .reindex(list(STATES))
        )
        fig2.add_bar(
            x=[STATES[r] for r in d.index],
            y=d["revenue_aud"],
            name=f"FY{f}",
            marker={"color": SERIES[i], "cornerradius": 4},
            hovertemplate=f"FY{f}<br>%{{x}}: $%{{y:,.0f}}<extra></extra>",
        )
    _style(
        fig2,
        "Perfect-foresight ceiling by financial year",
        "A handful of price-cap events make up much of the value, so it swings year to year.",
    )
    fig2.update_yaxes(title_text="$ per year", tickprefix="$")

    parts = [
        "<h1>Battery and EV backtest</h1><p class='lede'>Wholesale arbitrage is <b>not</b> a "
        "retail bill saving. Households on flat or time-of-use tariffs never see these prices; "
        "only a wholesale pass-through tariff, or a virtual power plant that shares its margin, "
        "gets near them.</p>",
        _fig_html(fig, first=True),
        _fig_html(fig2),
    ]
    ev_f = paths().outputs / "ev_backtest.csv"
    if ev_f.exists():
        ev = pd.read_csv(ev_f)
        ev = ev[ev["fy"] == fy]
        fig3 = go.Figure()
        ev_labels = {
            "plug_in_now": "Charge on plug-in (6 pm)",
            "smart_cheapest": "Overnight, cheapest slots",
            "smart_cleanest": "Overnight, cleanest slots",
            "daytime_solar": "Daytime 10 am-3 pm",
        }
        for i, (s, label) in enumerate(ev_labels.items()):
            d = ev[ev["strategy"] == s].set_index("region_id").reindex(list(STATES))
            fig3.add_bar(
                x=[STATES[r] for r in d.index],
                y=d["annual_cost_aud"],
                name=label,
                marker={"color": SERIES[i], "cornerradius": 4},
                customdata=d["annual_kg_co2e"],
                hovertemplate=f"{label}<br>%{{x}}: $%{{y:,.0f}} a year, %{{customdata:,.0f}} kg CO₂e<extra></extra>",
            )
        _style(
            fig3,
            f"Wholesale cost of charging an EV 10 kWh a day, FY{fy}",
            "Hover for the emissions. Daytime charging assumes the car is home in the middle of the day.",
        )
        fig3.update_yaxes(title_text="$ per year", tickprefix="$")
        parts.append(_fig_html(fig3))
    tbl = cur.assign(
        state=cur["region_id"].map(STATES), strategy=cur["strategy"].map(STRATEGY_LABELS)
    )
    tbl = tbl[["state", "strategy", "revenue_aud", "equivalent_cycles"]].round(0)
    parts.append(
        _table(
            tbl.rename(columns={"revenue_aud": "$ per year", "equivalent_cycles": "cycles"}),
            {"$ per year", "cycles"},
        )
    )
    p = out / "battery.html"
    p.write_text(_page("Battery and EV backtest", "".join(parts)))
    return p


def forecast_page(out: Path) -> Path:
    m = pd.read_csv(paths().outputs / "forecast_metrics.csv")
    m = m[m["region_id"] != "ALL"]
    labels = {
        "naive_24": "Same hour yesterday",
        "naive_168": "Same hour last week",
        "mean_7d": "7-day mean, same hour",
        "gbm": "Gradient-boosted model",
    }
    fig = go.Figure()
    for i, (k, label) in enumerate(labels.items()):
        d = m[m["model"] == k].set_index("region_id").reindex(list(STATES))
        fig.add_bar(
            x=[STATES[r] for r in d.index],
            y=d["mae"],
            name=label,
            marker={"color": SERIES[i], "cornerradius": 4},
            hovertemplate=f"{label}<br>%{{x}}: MAE $%{{y:.1f}}/MWh<extra></extra>",
        )
    _style(
        fig,
        "Next-day hourly price forecast: mean absolute error, FY2026",
        "Lower is better. Refit monthly on all earlier data; scored on the following month.",
    )
    fig.update_yaxes(title_text="MAE ($/MWh)", tickprefix="$")

    pr = pd.read_parquet(paths().outputs / "forecast_predictions.parquet")
    wk = pr[
        (pr["region_id"] == "SA1")
        & (pr["hour_start_nem"] >= "2025-10-06")
        & (pr["hour_start_nem"] < "2025-10-13")
    ]
    fig2 = go.Figure()
    for i, (col, label) in enumerate(
        [
            ("price_per_mwh", "Actual"),
            ("pred_gbm", "Gradient-boosted model"),
            ("pred_naive_24", "Same hour yesterday"),
        ]
    ):
        fig2.add_scatter(
            x=wk["hour_start_nem"],
            y=wk[col],
            name=label,
            mode="lines",
            line={"width": 2, "color": [INK, SERIES[3], SERIES[0]][i]},
            hovertemplate=f"{label}: $%{{y:.0f}}<extra></extra>",
        )
    _style(fig2, "One week in SA, October 2025", "Hourly average price, NEM time.")
    fig2.update_layout(hovermode="x unified")
    fig2.update_yaxes(title_text="$/MWh", tickprefix="$")
    allm = pd.read_csv(paths().outputs / "forecast_metrics.csv")
    allm = allm[allm["region_id"] == "ALL"].assign(model=lambda d: d["model"].map(labels))
    body = (
        "<h1>Next-day price forecast</h1><p class='lede'>Forecast all 24 hours of tomorrow "
        "from what is known by midnight.</p>"
        + _fig_html(fig, first=True)
        + _fig_html(fig2)
        + _table(
            allm[["model", "mae", "mae_below_300", "improvement_vs_naive_24_pct"]].rename(
                columns={
                    "mae": "MAE $/MWh",
                    "mae_below_300": "MAE, hours < $300",
                    "improvement_vs_naive_24_pct": "% better than yesterday",
                }
            ),
            {"MAE $/MWh", "MAE, hours < $300", "% better than yesterday"},
        )
    )
    p = out / "forecast.html"
    p.write_text(_page("Price forecast", body))
    return p


def spikes_page(out: Path) -> Path:
    ex = pd.read_csv(paths().outputs / "spike_explanations.csv")
    ev = pd.read_csv(paths().outputs / "spike_events.csv")
    ex = ex.merge(
        ev[["event_id", "rank", "n_spike_intervals", "severity_mwh_dollars"]], on="event_id"
    )
    counts = ex["cause"].value_counts().sort_values()
    fig = go.Figure(
        go.Bar(
            x=counts.values,
            y=[c.replace("_", " ") for c in counts.index],
            orientation="h",
            marker={"color": SERIES[0], "cornerradius": 4},
            hovertemplate="%{y}: %{x} events<extra></extra>",
        )
    )
    clf = ", ".join(sorted(ex["classifier"].unique()))
    _style(
        fig,
        "What caused the 50 most severe price events, FY2023-FY2024",
        f"Primary cause per event. Classifier: {clf}.",
        height=360,
    )
    fig.update_layout(showlegend=False, margin={"l": 160})
    fig.update_xaxes(title_text="events", showgrid=True, gridcolor=GRID)
    fig.update_yaxes(showgrid=False)
    tbl = ex.sort_values("rank")[
        [
            "rank",
            "region",
            "start_nem",
            "peak_price_per_mwh",
            "cause",
            "confidence",
            "explanation",
            "cited_notice_ids",
        ]
    ].copy()
    tbl["peak_price_per_mwh"] = tbl["peak_price_per_mwh"].map(lambda v: f"${v:,.0f}")
    tbl["cited_notice_ids"] = tbl["cited_notice_ids"].fillna("").astype(str).str.replace(";", ", ")
    body = (
        "<h1>Price spike explainer</h1><p class='lede'>Events ranked by severity: dollars "
        "above $300/MWh that one MWh of flat load would have paid across the event. Notice "
        "IDs are AEMO market notice numbers; search them at "
        "<a href='https://www.aemo.com.au/market-notices'>aemo.com.au/market-notices</a>.</p>"
        + _fig_html(fig, first=True)
        + _table(
            tbl.rename(
                columns={
                    "peak_price_per_mwh": "peak",
                    "start_nem": "start (NEM time)",
                    "cited_notice_ids": "notices",
                }
            ),
            {"rank", "peak"},
        )
    )
    p = out / "spikes.html"
    p.write_text(_page("Price spike explainer", body))
    return p


def index_page(out: Path) -> Path:
    o = paths().outputs
    cw = pd.read_csv(o / "charging_windows.csv")
    bt = pd.read_csv(o / "battery_backtest.csv")
    fm = pd.read_csv(o / "forecast_metrics.csv")
    fy = int(bt["fy"].max())
    sa = cw[(cw["region_id"] == "SA1") & (cw["objective"] == "balanced")]
    gbm = fm[(fm["region_id"] == "ALL") & (fm["model"] == "gbm")].iloc[0]
    cur = bt[bt["fy"] == fy].pivot_table(
        index="region_id", columns="strategy", values="revenue_aud"
    )
    items = "".join(
        f"<tr><td>{STATES[r]}</td><td class='num'>${cur.loc[r, 'lp_perfect']:,.0f}</td>"
        f"<td class='num'>${cur.loc[r].get('lp_forecast', float('nan')):,.0f}</td>"
        f"<td class='num'>${cur.loc[r, 'solar_soak']:,.0f}</td>"
        f"<td class='num'>${cur.loc[r, 'night_rule']:,.0f}</td></tr>"
        for r in STATES
    )
    sa_rows = "".join(f"<li>{r.season}: {r.window_label}</li>" for r in sa.itertuples())
    body = f"""<h1>Clean Hours</h1>
<p class='lede'>When is Australia's grid cheapest and cleanest, and what is that worth to a household?
Four financial years (FY{fy - 3}-FY{fy}) of 5-minute AEMO data for NSW, QLD, VIC, SA and TAS.</p>
<div class='card'><h3>When should I charge my EV in SA? (FY{fy}, best blend of cheap and clean)</h3><ul>{sa_rows}</ul></div>
<div class='card'><h3>13.5 kWh home battery, wholesale arbitrage, FY{fy} ($ a year)</h3>
<table><thead><tr><th>State</th><th>LP, perfect foresight</th><th>LP, forecast</th><th>Rule: midday charge</th><th>Rule: night charge</th></tr></thead><tbody>{items}</tbody></table></div>
<div class='card'><h3>Forecast</h3><p>The next-day model's MAE is ${gbm["mae"]:.1f}/MWh, {gbm["improvement_vs_naive_24_pct"]:.1f}% better than "same hour yesterday".</p></div>
"""
    p = out / "index.html"
    p.write_text(_page("Clean Hours", body))
    return p


def readme_heatmap_png(out: Path, region: str = "NSW1") -> Path:
    """Static one-state heatmap (price beside carbon) for the README.

    GitHub can't render the Plotly HTML, so this writes a PNG with the same scales as
    clean_hours_page. Needs kaleido and a local Chrome, so it is not part of render_all.
    """
    hm = pd.read_csv(paths().outputs / "clean_hours_heatmap.csv")
    fy = int(hm["fy"].max())
    d = hm[(hm["fy"] == fy) & (hm["region_id"] == region)]
    months = [MONTHS[m - 1] for m in sorted(d["local_month"].unique())]
    fig = make_subplots(
        rows=1,
        cols=2,
        horizontal_spacing=0.13,
        subplot_titles=("Average price ($/MWh)", "Carbon intensity (kg CO₂e/MWh)"),
    )
    for col, (value, scale, bar_x, unit) in enumerate(
        [
            ("avg_price_per_mwh", PRICE_SCALE, 0.435, "$/MWh"),
            ("carbon_intensity_kg_per_mwh", CARBON_SCALE, 1.0, "kg/MWh"),
        ],
        start=1,
    ):
        piv = d.pivot(index="local_month", columns="local_hour", values=value)
        extra = {"zmin": PRICE_MIN, "zmax": PRICE_MAX} if col == 1 else {}
        fig.add_trace(
            go.Heatmap(
                z=piv.values,
                x=list(piv.columns),
                y=months,
                colorscale=scale,
                xgap=1,
                ygap=1,
                colorbar={"x": bar_x, "len": 0.85, "thickness": 12, "title": {"text": unit}},
                **extra,
            ),
            row=1,
            col=col,
        )
    _style(
        fig,
        f"{STATES[region]}: midday is the cheapest and the cleanest time to use power",
        f"FY{fy} (Jul {fy - 1} to Jun {fy}), AEMO 5-minute data, hour of day on the local clock. "
        f"Price colours capped at {PRICE_MIN} to {PRICE_MAX} $/MWh; white is zero, blue negative.",
        height=430,
    )
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
    fig.update_xaxes(title_text="Local hour (start of hour)", dtick=3)
    fig.update_layout(width=1000, margin={"l": 50, "r": 20, "t": 100, "b": 50})
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.write_image(out, scale=2)
    return out


def render_all() -> list[Path]:
    out = paths().reports
    out.mkdir(exist_ok=True)
    pages = [clean_hours_page(out), forecast_page(out), spikes_page(out)]
    if (paths().outputs / "battery_backtest.csv").exists():
        pages += [battery_page(out), index_page(out)]
    return pages
