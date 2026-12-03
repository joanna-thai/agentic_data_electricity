"""Turn NEMWEB monthly archive files into month-partitioned Parquet.

Layout::

    data/raw/<table>/month=YYYY-MM/part-<n>.parquet
    data/raw/<table>/month=YYYY-MM/_SUCCESS.json   # row count, source files, timestamp

Re-runs are safe: a partition with a ``_SUCCESS.json`` is skipped unless ``force``.
Parquet is written to a temp name and renamed, so a crash never leaves a half file that
looks finished. Zips and extracted CSVs are deleted once their partition is written.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from . import nemweb
from .config import load_config, paths
from .mms_csv import read_sections

TS = "strptime(\"{c}\", '%Y/%m/%d %H:%M:%S')"

# Fact tables are typed at ingest (smaller Parquet); everything else stays VARCHAR and is
# cast in dbt staging, so a schema change upstream can never break the download step.
FACT_SPECS: dict[str, dict[str, str]] = {
    "DISPATCHPRICE": {
        "SETTLEMENTDATE": "ts",
        "RUNNO": "INTEGER",
        "REGIONID": "VARCHAR",
        "INTERVENTION": "INTEGER",
        "RRP": "DOUBLE",
        "APCFLAG": "INTEGER",
        "MARKETSUSPENDEDFLAG": "INTEGER",
        "PRICE_STATUS": "VARCHAR",
        "LASTCHANGED": "ts",
    },
    "DISPATCHREGIONSUM": {
        "SETTLEMENTDATE": "ts",
        "RUNNO": "INTEGER",
        "REGIONID": "VARCHAR",
        "INTERVENTION": "INTEGER",
        "TOTALDEMAND": "DOUBLE",
        "AVAILABLEGENERATION": "DOUBLE",
        "DEMANDFORECAST": "DOUBLE",
        "DISPATCHABLEGENERATION": "DOUBLE",
        "NETINTERCHANGE": "DOUBLE",
        "SS_SOLAR_UIGF": "DOUBLE",
        "SS_WIND_UIGF": "DOUBLE",
        "SS_SOLAR_CLEAREDMW": "DOUBLE",
        "SS_WIND_CLEAREDMW": "DOUBLE",
        "LASTCHANGED": "ts",
    },
    "DISPATCH_UNIT_SCADA": {
        "SETTLEMENTDATE": "ts",
        "DUID": "VARCHAR",
        "SCADAVALUE": "DOUBLE",
    },
}
SORT_KEYS = {
    "DISPATCH_UNIT_SCADA": "DUID, SETTLEMENTDATE",
    "DISPATCHPRICE": "REGIONID, SETTLEMENTDATE",
    "DISPATCHREGIONSUM": "REGIONID, SETTLEMENTDATE",
}


@dataclass
class PartitionResult:
    table: str
    month: str
    status: str  # written | skipped | missing | error
    rows: int = 0
    detail: str = ""


def partition_dir(table: str, month: str) -> Path:
    return paths().raw / table.lower() / f"month={month}"


def _projection(table: str, available: set[str]) -> str:
    spec = FACT_SPECS.get(table)
    if spec is None:
        return "*"
    parts = []
    for col, typ in spec.items():
        if col not in available:
            sql_type = "TIMESTAMP" if typ == "ts" else typ
            parts.append(f'CAST(NULL AS {sql_type}) AS "{col}"')
        elif typ == "ts":
            parts.append(f'{TS.format(c=col)} AS "{col}"')
        else:
            parts.append(f'TRY_CAST("{col}" AS {typ}) AS "{col}"')
    return ", ".join(parts)


def ingest_partition(table: str, month: str, force: bool = False) -> PartitionResult:
    out_dir = partition_dir(table, month)
    marker = out_dir / "_SUCCESS.json"
    if marker.exists() and not force:
        return PartitionResult(table, month, "skipped", json.loads(marker.read_text())["rows"])
    files = nemweb.table_files(month, table)
    if not files:
        return PartitionResult(table, month, "missing", detail="no archive file for this month")

    work = paths().downloads / month / table
    tmp_dir = out_dir.with_name(out_dir.name + ".tmp")
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True)
    con = duckdb.connect()
    total = 0
    try:
        for i, name in enumerate(files):
            zpath = nemweb.download(month, name, work / name.replace("#", "_"))
            with zipfile.ZipFile(zpath) as zf:
                member = next(m for m in zf.namelist() if m.upper().endswith(".CSV"))
                csv_path = work / Path(member).name.replace("#", "_")
                with zf.open(member) as src, open(csv_path, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
            sections = read_sections(csv_path, con, parallel=table in FACT_SPECS)
            rels = list(sections.values())
            if not rels:
                continue
            # Same table at several schema versions -> union by column name.
            union_sql = " UNION ALL BY NAME ".join(
                f"(SELECT * FROM rel_{j})" for j in range(len(rels))
            )
            for j, rel in enumerate(rels):
                con.register(f"rel_{j}", rel)
            con.execute(f"CREATE OR REPLACE TEMP TABLE _sec AS {union_sql}")
            available = {c.upper() for c in con.table("_sec").columns}
            order = SORT_KEYS.get(table)
            order_sql = f"ORDER BY {order}" if order else ""
            snapshot = "" if table in FACT_SPECS else f", '{month}' AS SNAPSHOT_MONTH"
            part = tmp_dir / f"part-{i}.parquet"
            con.execute(
                f"COPY (SELECT {_projection(table, available)}{snapshot} FROM _sec {order_sql}) "
                f"TO '{part.as_posix()}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 500000)"
            )
            total += con.execute(f"SELECT count(*) FROM '{part.as_posix()}'").fetchone()[0]
            csv_path.unlink(missing_ok=True)
        (tmp_dir / "_SUCCESS.json").write_text(
            json.dumps(
                {
                    "table": table,
                    "month": month,
                    "rows": total,
                    "source_files": files,
                    "ingested_at": datetime.now(UTC).isoformat(timespec="seconds"),
                },
                indent=2,
            )
        )
        shutil.rmtree(out_dir, ignore_errors=True)
        tmp_dir.rename(out_dir)
        shutil.rmtree(work, ignore_errors=True)
        return PartitionResult(table, month, "written", total)
    except Exception as e:  # noqa: BLE001 - reported per partition, never kills the run
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return PartitionResult(table, month, "error", detail=f"{type(e).__name__}: {e}")
    finally:
        con.close()


def ingest(
    months: list[str], tables: list[str], force: bool = False, workers: int = 4, progress=None
) -> list[PartitionResult]:
    jobs = [(t, m) for m in months for t in tables]
    results: list[PartitionResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(ingest_partition, t, m, force): (t, m) for t, m in jobs}
        for fut in as_completed(futs):
            r = fut.result()
            results.append(r)
            if progress:
                progress(r)
    return sorted(results, key=lambda r: (r.table, r.month))


def default_tables(groups: list[str] | None = None) -> list[str]:
    cfg = load_config()["tables"]
    groups = groups or ["facts", "registration", "notices"]
    return [t for g in groups for t in cfg[g]]


def status() -> list[dict]:
    rows = []
    raw = paths().raw
    if not raw.exists():
        return rows
    for marker in sorted(raw.glob("*/month=*/_SUCCESS.json")):
        rows.append(json.loads(marker.read_text()))
    return rows
