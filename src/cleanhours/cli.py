"""``bench``: the single command-line entry point for the Clean Hours pipeline."""

from __future__ import annotations

import subprocess
import sys

import typer
from rich.console import Console
from rich.table import Table

from .config import load_config, month_range, paths, window_months

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)
console = Console()


def _months(start: str | None, end: str | None) -> list[str]:
    if start or end:
        w = load_config()["window"]
        return month_range(start or w["start"], end or w["end"])
    return window_months()


@app.command()
def ingest(
    start: str = typer.Option(None, help="First month, YYYY-MM (default: config window)"),
    end: str = typer.Option(None, help="Last month, YYYY-MM"),
    tables: str = typer.Option(None, help="Comma-separated table names (default: all)"),
    force: bool = typer.Option(False, help="Re-download partitions that already exist"),
    workers: int = typer.Option(4, help="Parallel downloads"),
):
    """Download NEMWEB monthly archives into month-partitioned Parquet."""
    from .ingest import default_tables
    from .ingest import ingest as run

    months = _months(start, end)
    tbls = [t.strip().upper() for t in tables.split(",")] if tables else default_tables()
    notices_tables = set(load_config()["tables"]["notices"])
    nw = load_config()["notices_window"]
    notice_months = set(month_range(nw["start"], nw["end"]))

    def show(r):
        colour = {"written": "green", "skipped": "dim", "missing": "yellow", "error": "red"}[
            r.status
        ]
        console.print(
            f"[{colour}]{r.status:8}[/] {r.table:22} {r.month}  {r.rows:>12,}  {r.detail}"
        )

    fact_tables = [t for t in tbls if t not in notices_tables]
    results = run(months, fact_tables, force=force, workers=workers, progress=show)
    nt = [t for t in tbls if t in notices_tables]
    if nt:
        results += run(
            sorted(set(months) & notice_months), nt, force=force, workers=workers, progress=show
        )
    errors = [r for r in results if r.status == "error"]
    written = sum(r.rows for r in results if r.status in ("written", "skipped"))
    console.print(f"\n{len(results)} partitions, {written:,} rows on disk, {len(errors)} errors")
    if errors:
        raise typer.Exit(1)


@app.command()
def status():
    """Show what is on disk: rows per table, months covered."""
    from .ingest import status as st

    rows = st()
    if not rows:
        console.print("No data yet. Run [bold]bench ingest[/].")
        return
    agg: dict[str, dict] = {}
    for r in rows:
        a = agg.setdefault(r["table"], {"rows": 0, "months": []})
        a["rows"] += r["rows"]
        a["months"].append(r["month"])
    t = Table("table", "months", "first", "last", "rows")
    for name, a in sorted(agg.items()):
        ms = sorted(a["months"])
        t.add_row(name, str(len(ms)), ms[0], ms[-1], f"{a['rows']:,}")
    console.print(t)
    console.print(f"Total rows: {sum(a['rows'] for a in agg.values()):,}")


@app.command()
def build(select: str = typer.Option(None, help="dbt --select expression")):
    """Run dbt (seed + run + test) against the Parquet lake."""
    import os

    args = ["dbt", "build", "--project-dir", "dbt", "--profiles-dir", "dbt"]
    if select:
        args += ["--select", select]
    env = {**os.environ, "CLEANHOURS_DATA_DIR": str(paths().data)}
    r = subprocess.run(args, cwd=paths().root, env=env)
    raise typer.Exit(r.returncode)


@app.command()
def forecast():
    """Train the next-day price forecast and compare with naive baselines."""
    from .forecast import run

    metrics = run()
    console.print(metrics.to_string(index=False))


@app.command()
def backtest(
    strategy: str = typer.Option(
        "all", help="all | lp_perfect | lp_forecast | night_rule | solar_soak"
    ),
):
    """Backtest battery and EV charging strategies and report their dollar value."""
    from .battery import run

    summary = run(strategy)
    console.print(summary.to_string(index=False))


spikes_app = typer.Typer(help="Detect, explain and evaluate price spikes.", no_args_is_help=True)
app.add_typer(spikes_app, name="spikes")


@spikes_app.command("detect")
def spikes_detect():
    """Find price events and attach candidate market notices."""
    from .spikes import detect_and_package

    events = detect_and_package()
    console.print(f"{len(events)} events packaged -> outputs/spike_events.csv")


@spikes_app.command("classify")
def spikes_classify(
    limit: int = typer.Option(None, help="Only classify the first N events"),
    offline: bool = typer.Option(False, help="Use only the cache and rule-based fallback"),
):
    """Classify each event's cause with Claude (cached), falling back to rules offline."""
    from .spikes import classify_all

    df = classify_all(limit=limit, offline=offline)
    console.print(df.groupby(["classifier", "cause"]).size().to_string())


@spikes_app.command("eval")
def spikes_eval():
    """Score classifications against the hand-labelled test set."""
    from .spikes import evaluate

    report = evaluate()
    console.print(report)


@app.command("investigate-spike")
def investigate_spike(region: str, when: str, offline: bool = typer.Option(False)):
    """Explain one moment: `bench investigate-spike SA1 "2024-06-12 18:30"`."""
    from .spikes import investigate

    console.print(investigate(region, when, offline=offline))


@app.command()
def viz():
    """Render the Plotly reports into reports/."""
    from .viz import render_all

    for p in render_all():
        console.print(f"wrote {p}")


@app.command()
def export():
    """Export mart tables to outputs/ (CSV) for Power BI and the README."""
    from .exports import export_marts

    for p in export_marts():
        console.print(f"wrote {p}")


@app.command()
def powerbi():
    """Regenerate the Power BI project (PBIP + TMDL) from outputs/*.csv."""
    r = subprocess.run([sys.executable, str(paths().root / "scripts" / "generate_pbip.py")])
    raise typer.Exit(r.returncode)


@app.command("all")
def run_all(skip_ingest: bool = False):
    """Ingest, build, export, forecast, backtest, spikes, viz and Power BI, in order."""
    steps = [] if skip_ingest else [["ingest"]]
    steps += [
        ["build"],
        ["export"],
        ["forecast"],
        ["backtest"],
        ["spikes", "detect"],
        ["spikes", "classify"],
        ["spikes", "eval"],
        ["viz"],
        ["powerbi"],
    ]
    for s in steps:
        console.rule(" ".join(s))
        r = subprocess.run([sys.executable, "-m", "cleanhours.cli", *s])
        if r.returncode != 0:
            raise typer.Exit(r.returncode)


if __name__ == "__main__":
    app()
