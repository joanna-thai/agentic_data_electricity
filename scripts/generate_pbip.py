"""Generate the Power BI project (PBIP, TMDL semantic model + report) from outputs/*.csv.

Run after `bench export` / `bench backtest`. Column types are inferred from the CSVs, so the
model can never reference a column the data doesn't have. Lineage tags are deterministic
(UUID5 of the object path), so regenerating produces a clean diff.

Open powerbi/CleanHours.pbip in Power BI Desktop, set the OutputsFolder parameter to the
absolute path of this repo's outputs/ folder (with a trailing slash), and refresh.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
PBI = ROOT / "powerbi"
SM = PBI / "CleanHours.SemanticModel"
RPT = PBI / "CleanHours.Report"
NS = uuid.UUID("6f1c5c1e-8f0e-4c55-9a4e-0c1ea2b0d7a1")

TABLES = {  # table name -> (csv, description)
    "RegionDaily": (
        "region_daily.csv",
        "Daily price, carbon and renewables by state (local dates).",
    ),
    "Heatmap": ("clean_hours_heatmap.csv", "Price and carbon by state, FY, month and local hour."),
    "CleanHoursIndex": (
        "clean_hours_index.csv",
        "The published index: state x season x local hour, index FY.",
    ),
    "ChargingWindows": (
        "charging_windows.csv",
        "Best 3-hour charging windows by state and season.",
    ),
    "BatteryBacktest": (
        "battery_backtest.csv",
        "13.5 kWh battery wholesale arbitrage by strategy, state and FY.",
    ),
    "EvBacktest": (
        "ev_backtest.csv",
        "Annual wholesale cost and emissions of EV charging strategies.",
    ),
    "ForecastMetrics": (
        "forecast_metrics.csv",
        "Next-day forecast MAE vs naive baselines, FY2026.",
    ),
    "SpikeExplanations": ("spike_explanations.csv", "Top 50 price events with classified cause."),
    "FuelMix": ("fuel_mix_fy.csv", "Grid-scale generation by fuel, state and FY (GWh)."),
}
DATE_COLS = {"local_date"}

MEASURES = [
    (
        "Avg Price ($/MWh)",
        "AVERAGE ( RegionDaily[avg_price_per_mwh] )",
        "\\$#,0.00",
        "Time-weighted average wholesale price (mean of daily means; every day has 288 intervals).",
    ),
    (
        "Carbon Intensity (kg/MWh)",
        "DIVIDE ( SUMX ( RegionDaily, RegionDaily[carbon_intensity_kg_per_mwh] * RegionDaily[generation_gwh] ), "
        "SUM ( RegionDaily[generation_gwh] ) )",
        "#,0",
        "Energy-weighted grid-scale carbon intensity. Excludes rooftop PV and imports.",
    ),
    (
        "Renewable Share",
        "DIVIDE ( SUMX ( RegionDaily, RegionDaily[renewable_share] * RegionDaily[generation_gwh] ), "
        "SUM ( RegionDaily[generation_gwh] ) )",
        "0.0%",
        "Energy-weighted renewable share of grid-scale generation.",
    ),
    (
        "Negative Price Share",
        "AVERAGE ( RegionDaily[share_negative_price] )",
        "0.0%",
        "Share of 5-minute intervals with a price below zero.",
    ),
    (
        "Heatmap Avg Price",
        "AVERAGE ( Heatmap[avg_price_per_mwh] )",
        "\\$#,0",
        "Average price for the selected state, month and hour cells.",
    ),
    (
        "Heatmap Carbon",
        "AVERAGE ( Heatmap[carbon_intensity_kg_per_mwh] )",
        "#,0",
        "Carbon intensity for the selected cells (cells are already energy-weighted).",
    ),
    (
        "Battery $ per Year",
        "AVERAGE ( BatteryBacktest[revenue_aud] )",
        "\\$#,0",
        "Wholesale arbitrage per year for the selected strategy. Not a retail bill saving.",
    ),
    (
        "Battery $ Perfect Foresight",
        'CALCULATE ( [Battery $ per Year], BatteryBacktest[strategy] = "lp_perfect" )',
        "\\$#,0",
        "Upper bound: LP with perfect knowledge of prices.",
    ),
    (
        "Battery $ Solar Soak",
        'CALCULATE ( [Battery $ per Year], BatteryBacktest[strategy] = "solar_soak" )',
        "\\$#,0",
        "Rule: charge 10:00-15:00, discharge 17:00-22:00 local.",
    ),
    (
        "Battery $ Night Rule",
        'CALCULATE ( [Battery $ per Year], BatteryBacktest[strategy] = "night_rule" )',
        "\\$#,0",
        "Rule: charge from midnight, discharge 17:00-21:00 local.",
    ),
    (
        "Forecast MAE",
        "AVERAGE ( ForecastMetrics[mae] )",
        "\\$#,0.00",
        "Mean absolute error, $/MWh.",
    ),
    (
        "Forecast Gain vs Naive",
        'CALCULATE ( AVERAGE ( ForecastMetrics[improvement_vs_naive_24_pct] ), ForecastMetrics[model] = "gbm", '
        'ForecastMetrics[region_id] = "ALL" ) / 100',
        "0.0%",
        "MAE improvement of the GBM over same-hour-yesterday.",
    ),
    (
        "Spike Events",
        "COUNTROWS ( SpikeExplanations )",
        "#,0",
        "Number of classified price events.",
    ),
]

RELATIONSHIPS = [
    (t, "region_id", "Region", "region_id")
    for t in [
        "RegionDaily",
        "Heatmap",
        "CleanHoursIndex",
        "ChargingWindows",
        "BatteryBacktest",
        "EvBacktest",
        "FuelMix",
    ]
] + [
    ("SpikeExplanations", "region", "Region", "region_id"),
    ("RegionDaily", "local_date", "Date", "Date"),
]


def tag(*parts: str) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def infer(series: pd.Series, name: str) -> tuple[str, str]:
    if name in DATE_COLS:
        return "dateTime", "type date"
    if pd.api.types.is_integer_dtype(series):
        return "int64", "Int64.Type"
    if pd.api.types.is_float_dtype(series):
        return "double", "type number"
    if pd.api.types.is_bool_dtype(series):
        return "boolean", "type logical"
    return "string", "type text"


def table_tmdl(name: str, csv: str, desc: str) -> str:
    df = pd.read_csv(OUT / csv, nrows=2000)
    lines = [f"/// {desc}", f"table {name}", f"\tlineageTag: {tag(name)}", ""]
    types = []
    for col in df.columns:
        dt, mtype = infer(df[col], col)
        types.append(f'{{"{col}", {mtype}}}')
        summarize = (
            "sum"
            if dt in ("int64", "double")
            and not col.endswith(("_id", "fy", "hour", "month", "rank"))
            else "none"
        )
        lines += [f"\tcolumn {col}", f"\t\tdataType: {dt}"]
        if dt == "dateTime":
            lines.append("\t\tformatString: yyyy-mm-dd")
        lines += [
            f"\t\tlineageTag: {tag(name, col)}",
            f"\t\tsummarizeBy: {summarize}",
            f"\t\tsourceColumn: {col}",
            "",
        ]
    m = [
        "let",
        f'    Source = Csv.Document(File.Contents(OutputsFolder & "{csv}"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
        "    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
        f'    Typed = Table.TransformColumnTypes(Promoted, {{{", ".join(types)}}}, "en-US")',
        "in",
        "    Typed",
    ]
    lines += [f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource ="]
    lines += [f"\t\t\t\t{x}" for x in m]
    lines.append("")
    return "\n".join(lines)


def region_tmdl() -> str:
    rows = [
        ("NSW1", "NSW", "New South Wales"),
        ("QLD1", "QLD", "Queensland"),
        ("VIC1", "VIC", "Victoria"),
        ("SA1", "SA", "South Australia"),
        ("TAS1", "TAS", "Tasmania"),
    ]
    literal = ", ".join(f'{{"{a}", "{b}", "{c}"}}' for a, b, c in rows)
    lines = ["/// NEM regions.", "table Region", f"\tlineageTag: {tag('Region')}", ""]
    for col in ("region_id", "state", "state_name"):
        lines += [
            f"\tcolumn {col}",
            "\t\tdataType: string",
            f"\t\tlineageTag: {tag('Region', col)}",
            "\t\tsummarizeBy: none",
            f"\t\tsourceColumn: {col}",
            "",
        ]
    lines += [
        "\tpartition Region = m",
        "\t\tmode: import",
        "\t\tsource =",
        f"\t\t\t\t#table(type table [region_id = text, state = text, state_name = text], {{{literal}}})",
        "",
    ]
    return "\n".join(lines)


def date_tmdl() -> str:
    return "\n".join(
        [
            "/// Calendar on local dates, Australian financial year (FY ends 30 June).",
            "table Date",
            f"\tlineageTag: {tag('Date')}",
            "\tdataCategory: Time",
            "",
            "\tcolumn Date",
            "\t\tdataType: dateTime",
            "\t\tisKey",
            "\t\tformatString: yyyy-mm-dd",
            f"\t\tlineageTag: {tag('Date', 'Date')}",
            "\t\tsummarizeBy: none",
            "\t\tsourceColumn: [Date]",
            "",
            "\tcolumn FY",
            "\t\tdataType: int64",
            f"\t\tlineageTag: {tag('Date', 'FY')}",
            "\t\tsummarizeBy: none",
            "\t\tsourceColumn: [FY]",
            "",
            "\tcolumn Month",
            "\t\tdataType: int64",
            f"\t\tlineageTag: {tag('Date', 'Month')}",
            "\t\tsummarizeBy: none",
            "\t\tsourceColumn: [Month]",
            "",
            "\tpartition Date = calculated",
            "\t\tmode: import",
            "\t\tsource = ADDCOLUMNS ( CALENDAR ( MIN ( RegionDaily[local_date] ), MAX ( RegionDaily[local_date] ) ), "
            '"FY", YEAR ( [Date] ) + IF ( MONTH ( [Date] ) >= 7, 1, 0 ), "Month", MONTH ( [Date] ) )',
            "",
        ]
    )


def measures_tmdl() -> str:
    lines = [
        "/// All measures live here.",
        "table _Measures",
        f"\tlineageTag: {tag('_Measures')}",
        "",
    ]
    for name, expr, fmt, desc in MEASURES:
        lines += [
            f"\t/// {desc}",
            f"\tmeasure '{name}' = {expr}",
            f"\t\tformatString: {fmt}",
            f"\t\tlineageTag: {tag('_Measures', name)}",
            "",
        ]
    lines += [
        "\tpartition _Measures = m",
        "\t\tmode: import",
        "\t\tsource =",
        "\t\t\t\t#table(type table [Placeholder = text], {})",
        "",
        "\tcolumn Placeholder",
        "\t\tdataType: string",
        "\t\tisHidden",
        f"\t\tlineageTag: {tag('_Measures', 'Placeholder')}",
        "\t\tsummarizeBy: none",
        "\t\tsourceColumn: Placeholder",
        "",
    ]
    return "\n".join(lines)


def visual(
    name: str, vtype: str, x: int, y: int, w: int, h: int, projections: dict, title: str
) -> dict:
    """A legacy-format visual container. projections: role -> list of (entity, prop, is_measure)."""
    froms, selects, proj = {}, [], {}
    for role, fields in projections.items():
        proj[role] = []
        for entity, prop, is_measure in fields:
            alias = froms.setdefault(entity, f"t{len(froms)}")
            ref = f"{entity}.{prop}"
            kind = "Measure" if is_measure else "Column"
            selects.append(
                {
                    kind: {"Expression": {"SourceRef": {"Source": alias}}, "Property": prop},
                    "Name": ref,
                }
            )
            proj[role].append({"queryRef": ref})
    cfg = {
        "name": name,
        "layouts": [{"id": 0, "position": {"x": x, "y": y, "width": w, "height": h}}],
        "singleVisual": {
            "visualType": vtype,
            "projections": proj,
            "prototypeQuery": {
                "Version": 2,
                "From": [{"Name": a, "Entity": e, "Type": 0} for e, a in froms.items()],
                "Select": selects,
            },
            "vcObjects": {
                "title": [
                    {
                        "properties": {
                            "show": {"expr": {"Literal": {"Value": "true"}}},
                            "text": {"expr": {"Literal": {"Value": f"'{title}'"}}},
                        }
                    }
                ]
            },
        },
    }
    return {"x": x, "y": y, "z": 0, "width": w, "height": h, "config": json.dumps(cfg)}


def report_json() -> dict:
    M = "_Measures"
    overview = [
        visual(
            "card1",
            "card",
            20,
            20,
            300,
            120,
            {"Values": [(M, "Avg Price ($/MWh)", True)]},
            "Average price",
        ),
        visual(
            "card2",
            "card",
            340,
            20,
            300,
            120,
            {"Values": [(M, "Carbon Intensity (kg/MWh)", True)]},
            "Carbon intensity",
        ),
        visual(
            "card3",
            "card",
            660,
            20,
            300,
            120,
            {"Values": [(M, "Renewable Share", True)]},
            "Renewable share",
        ),
        visual(
            "slicer1",
            "slicer",
            980,
            20,
            280,
            120,
            {"Values": [("Region", "state", False)]},
            "State",
        ),
        visual(
            "line1",
            "lineChart",
            20,
            160,
            1240,
            260,
            {"Category": [("Date", "Date", False)], "Y": [(M, "Avg Price ($/MWh)", True)]},
            "Daily average price",
        ),
        visual(
            "line2",
            "lineChart",
            20,
            440,
            1240,
            260,
            {"Category": [("Date", "Date", False)], "Y": [(M, "Carbon Intensity (kg/MWh)", True)]},
            "Daily carbon intensity",
        ),
    ]
    clean = [
        visual(
            "slicer2", "slicer", 20, 20, 300, 120, {"Values": [("Region", "state", False)]}, "State"
        ),
        visual(
            "slicer3",
            "slicer",
            340,
            20,
            300,
            120,
            {"Values": [("Heatmap", "fy", False)]},
            "Financial year",
        ),
        visual(
            "matrix1",
            "pivotTable",
            20,
            160,
            620,
            540,
            {
                "Rows": [("Heatmap", "local_month", False)],
                "Columns": [("Heatmap", "local_hour", False)],
                "Values": [(M, "Heatmap Avg Price", True)],
            },
            "Average price, month x local hour",
        ),
        visual(
            "matrix2",
            "pivotTable",
            660,
            160,
            600,
            540,
            {
                "Rows": [("Heatmap", "local_month", False)],
                "Columns": [("Heatmap", "local_hour", False)],
                "Values": [(M, "Heatmap Carbon", True)],
            },
            "Carbon intensity, month x local hour",
        ),
    ]
    value = [
        visual(
            "bar1",
            "clusteredColumnChart",
            20,
            20,
            820,
            380,
            {
                "Category": [("Region", "state", False)],
                "Series": [("BatteryBacktest", "strategy", False)],
                "Y": [(M, "Battery $ per Year", True)],
            },
            "Battery wholesale arbitrage, $ per year",
        ),
        visual(
            "slicer4",
            "slicer",
            860,
            20,
            400,
            120,
            {"Values": [("BatteryBacktest", "fy", False)]},
            "Financial year",
        ),
        visual(
            "table1",
            "tableEx",
            20,
            420,
            1240,
            280,
            {
                "Values": [
                    ("SpikeExplanations", "region", False),
                    ("SpikeExplanations", "start_nem", False),
                    ("SpikeExplanations", "peak_price_per_mwh", False),
                    ("SpikeExplanations", "cause", False),
                    ("SpikeExplanations", "explanation", False),
                ]
            },
            "Top price events and their causes",
        ),
    ]
    sections = []
    for i, (name, vcs) in enumerate(
        [("Overview", overview), ("Clean Hours", clean), ("Value & Spikes", value)]
    ):
        sections.append(
            {
                "name": f"section{i}",
                "displayName": name,
                "displayOption": 1,
                "width": 1280,
                "height": 720,
                "ordinal": i,
                "visualContainers": vcs,
                "config": "{}",
                "filters": "[]",
            }
        )
    return {
        "config": json.dumps({"version": "5.43", "themeCollection": {}}),
        "layoutOptimization": 0,
        "sections": sections,
        "resourcePackages": [],
    }


def main() -> None:
    d = SM / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (PBI / "CleanHours.pbip").write_text(
        json.dumps(
            {
                "version": "1.0",
                "artifacts": [{"report": {"path": "CleanHours.Report"}}],
                "settings": {"enableAutoRecovery": True},
            },
            indent=2,
        )
        + "\n"
    )
    (SM / "definition.pbism").write_text(
        json.dumps({"version": "4.0", "settings": {}}, indent=2) + "\n"
    )
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1567\n")
    (d / "expressions.tmdl").write_text(
        "/// Absolute path to this repo's outputs folder, with a trailing slash.\n"
        'expression OutputsFolder = "C:\\\\clean-hours\\\\outputs\\\\" meta [IsParameterQuery = true, '
        'Type = "Text", IsParameterQueryRequired = true]\n'
        f"\tlineageTag: {tag('OutputsFolder')}\n"
    )
    names = ["Region", "Date", "_Measures", *TABLES]
    model = [
        "model Model",
        "\tculture: en-AU",
        "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
        "\tsourceQueryCulture: en-AU",
        "",
    ] + [f"ref table {n}" for n in names]
    (d / "model.tmdl").write_text("\n".join(model) + "\n")
    rels = []
    for frm_t, frm_c, to_t, to_c in RELATIONSHIPS:
        rels += [
            f"relationship {tag('rel', frm_t, frm_c)}",
            f"\tfromColumn: {frm_t}.{frm_c}",
            f"\ttoColumn: {to_t}.{to_c}",
            "",
        ]
    (d / "relationships.tmdl").write_text("\n".join(rels))
    (d / "tables" / "Region.tmdl").write_text(region_tmdl())
    (d / "tables" / "Date.tmdl").write_text(date_tmdl())
    (d / "tables" / "_Measures.tmdl").write_text(measures_tmdl())
    for name, (csv, desc) in TABLES.items():
        (d / "tables" / f"{name}.tmdl").write_text(table_tmdl(name, csv, desc))
    RPT.mkdir(parents=True, exist_ok=True)
    (RPT / "definition.pbir").write_text(
        json.dumps(
            {
                "version": "4.0",
                "datasetReference": {"byPath": {"path": "../CleanHours.SemanticModel"}},
            },
            indent=2,
        )
        + "\n"
    )
    (RPT / "report.json").write_text(json.dumps(report_json(), indent=2) + "\n")
    print(f"wrote {sum(1 for _ in PBI.rglob('*') if _.is_file())} files under {PBI}")


if __name__ == "__main__":
    main()
