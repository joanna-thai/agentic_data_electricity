"""Rewrite the README's headline-results block from outputs/*.csv.

Every number in the block is read from a committed output file, so the README can't drift
from the data. Run after `bench all` (it is the last step of `/validate`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
STATES = {"NSW1": "NSW", "QLD1": "QLD", "VIC1": "VIC", "SA1": "SA", "TAS1": "TAS"}


def money(v: float) -> str:
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


def raw_rows() -> int:
    total = 0
    for m in (ROOT / "data" / "raw").glob("*/month=*/_SUCCESS.json"):
        total += json.loads(m.read_text())["rows"]
    return total


def block() -> str:
    cw = pd.read_csv(OUT / "charging_windows.csv")
    bt = pd.read_csv(OUT / "battery_backtest.csv")
    fm = pd.read_csv(OUT / "forecast_metrics.csv")
    ev = pd.read_csv(OUT / "ev_backtest.csv")
    ex = pd.read_csv(OUT / "spike_explanations.csv")
    eval_txt = (
        (OUT / "spike_eval.txt").read_text().strip() if (OUT / "spike_eval.txt").exists() else ""
    )
    fy = int(bt["fy"].max())

    lines = []
    rows = raw_rows()
    if rows:
        lines.append(f"Data: **{rows:,} rows** ingested from AEMO NEMWEB (FY{fy - 3}-FY{fy}).\n")

    # 1. Clean hours
    lines.append(
        f"**Clean Hours, FY{fy}: best 3-hour window to charge (blend of cheap and clean, local time)**\n"
    )
    lines.append("| State | Summer | Autumn | Winter | Spring |")
    lines.append("|---|---|---|---|---|")
    bal = cw[cw["objective"] == "balanced"]
    for reg, st in STATES.items():
        d = bal[bal["region_id"] == reg].set_index("season")
        cells = [
            f"{d.loc[s, 'window_label']} ({money(d.loc[s, 'avg_price_per_mwh'])}, "
            f"{d.loc[s, 'carbon_intensity_kg_per_mwh']:.0f} kg)"
            for s in ("Summer", "Autumn", "Winter", "Spring")
        ]
        lines.append(f"| {st} | " + " | ".join(cells) + " |")
    lines.append(
        "\nEach cell: window, average $/MWh, kg CO2e/MWh. Full table: `outputs/charging_windows.csv`.\n"
    )

    # 2. Battery
    cur = bt[bt["fy"] == fy].pivot_table(
        index="region_id", columns="strategy", values="revenue_aud"
    )
    lines.append(f"**13.5 kWh home battery, wholesale arbitrage, FY{fy} ($ a year)**\n")
    lines.append(
        "| State | LP, perfect foresight (ceiling) | LP on GBM forecast | LP on yesterday's prices | Rule: midday charge | Rule: night charge |"
    )
    lines.append("|---|---|---|---|---|---|")
    for reg, st in STATES.items():
        r = cur.loc[reg]
        lines.append(
            f"| {st} | ${r['lp_perfect']:,.0f} | ${r.get('lp_forecast', float('nan')):,.0f} | "
            f"${r['lp_naive']:,.0f} | ${r['solar_soak']:,.0f} | ${r['night_rule']:,.0f} |"
        )
    avg = cur.mean()
    lines.append(
        f"| **Mean** | **${avg['lp_perfect']:,.0f}** | **${avg.get('lp_forecast', float('nan')):,.0f}** | "
        f"${avg['lp_naive']:,.0f} | ${avg['solar_soak']:,.0f} | ${avg['night_rule']:,.0f} |"
    )
    lines.append(
        "\n5 kW, 90% round trip, at most one cycle a day. Not a retail bill saving (see below).\n"
    )

    # 3. EV
    e = ev[ev["fy"] == fy].pivot_table(
        index="region_id", columns="strategy", values="annual_cost_aud"
    )
    saving = (e["plug_in_now"] - e["smart_cheapest"]).mean()
    kg = ev[ev["fy"] == fy].pivot_table(
        index="region_id", columns="strategy", values="annual_kg_co2e"
    )
    dkg = (kg["smart_cheapest"] - kg["plug_in_now"]).rename(index=STATES)
    up = ", ".join(f"{s} +{v:,.0f}" for s, v in dkg.sort_values(ascending=False).items() if v >= 1)
    down = ", ".join(f"{s} {v:,.0f}" for s, v in dkg.sort_values().items() if v <= -1)
    lines.append(
        f"**EV, 10 kWh a day:** charging in the cheapest overnight slots (picked with hindsight, "
        f"so an upper bound) instead of on plug-in at 6 pm saves ${saving:,.0f} a year at wholesale prices on average across states (FY{fy}). "
        f"Cheapest is not cleanest: kg CO2e a year changes by {up}"
        + (f"; {down}" if down else "")
        + ". `outputs/ev_backtest.csv` also has the cleanest-slot strategy.\n"
    )

    # 4. Forecast
    g = fm[(fm["region_id"] == "ALL") & (fm["model"] == "gbm")].iloc[0]
    n = fm[(fm["region_id"] == "ALL") & (fm["model"] == "naive_24")].iloc[0]
    lines.append(
        f"**Next-day price forecast, FY{fy} out of sample:** MAE ${g['mae']:.2f}/MWh vs "
        f'${n["mae"]:.2f} for "same hour yesterday", **{g["improvement_vs_naive_24_pct"]:.1f}% better** '
        f"({g['improvement_vs_naive_24_below_300_pct']:.1f}% on hours under $300).\n"
    )

    # 5. Spikes
    clf = ", ".join(sorted(ex["classifier"].unique()))
    counts = ex["cause"].value_counts()
    top = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in counts.items())
    lines.append(f"**Spike explainer:** {len(ex)} events classified by `{clf}`: {top}.")
    if eval_txt:
        lines.append("\n```\n" + eval_txt + "\n```")
    return "\n".join(lines)


def main() -> None:
    readme = ROOT / "README.md"
    text = readme.read_text()
    new = re.sub(
        r"(<!-- RESULTS:START -->\n).*?(\n<!-- RESULTS:END -->)",
        lambda m: m.group(1) + block() + m.group(2),
        text,
        flags=re.S,
    )
    readme.write_text(new)
    print("README results block updated")


if __name__ == "__main__":
    main()
