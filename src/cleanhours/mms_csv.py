"""Parser for AEMO's multi-section MMS CSV format.

An MMS CSV file mixes three kinds of row, told apart by the first field:

* ``C`` - comment / control rows (file header and the ``END OF REPORT`` trailer)
* ``I`` - a header row: ``I,<group>,<table>,<version>,<col1>,<col2>,...``
* ``D`` - a data row that belongs to the most recent ``I`` row with the same
  group, table and version

One file can hold several sections (different tables, or the same table at two schema
versions), and a table's columns change between versions. So we never trust column
positions: we read the ``I`` rows first, then pull each section's ``D`` rows by
(group, table, version) and name the columns from its own header.

DuckDB does the heavy lifting, so a 360 MB SCADA month parses in a few seconds.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

import duckdb


@dataclass(frozen=True)
class Section:
    group: str
    table: str
    version: str
    columns: tuple[str, ...]

    @property
    def key(self) -> str:
        return f"{self.group}.{self.table}.v{self.version}"


def scan_sections(path: Path) -> list[Section]:
    """Return every ``I`` header in the file, in order (fast binary scan)."""
    sections: list[Section] = []
    seen: set[tuple[str, str, str]] = set()
    with open(path, "rb") as f:
        for raw in f:
            if raw[:2] != b"I,":
                continue
            row = next(csv.reader(io.StringIO(raw.decode("utf-8", "replace").strip())))
            group, table, version = row[1], row[2], row[3]
            if (group, table, version) in seen:
                continue
            seen.add((group, table, version))
            sections.append(Section(group, table, version, tuple(c.upper() for c in row[4:])))
    return sections


def read_sections(
    path: Path, con: duckdb.DuckDBPyConnection | None = None, parallel: bool = True
) -> dict[Section, duckdb.DuckDBPyRelation]:
    """Return one all-VARCHAR relation per section, with the section's own column names.

    Use ``parallel=False`` for tables whose text fields can hold quoted newlines
    (market notices): DuckDB's parallel reader splits the file at raw newlines.
    """
    con = con or duckdb.connect()
    sections = scan_sections(path)
    if not sections:
        return {}
    width = max(10, *(4 + len(s.columns) for s in sections))
    cols = {f"c{i}": "VARCHAR" for i in range(width)}

    def load(par: bool) -> None:
        con.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE _mms AS
            SELECT * FROM read_csv(
                '{path.as_posix()}', header = false, columns = {cols!r},
                auto_detect = false, delim = ',', quote = '"', escape = '"',
                null_padding = true, strict_mode = false, max_line_size = 20000000,
                parallel = {str(par).lower()}
            ) WHERE c0 = 'D'
            """
        )

    try:
        load(parallel)
    except duckdb.NotImplementedException:
        # DuckDB's parallel reader occasionally refuses a file it cannot split safely
        # (seen on DISPATCH_UNIT_SCADA 2026-03). The single-threaded reader always works.
        load(False)
    out = {}
    for s in sections:
        select = ", ".join(f'c{i + 4} AS "{name}"' for i, name in enumerate(s.columns))
        rel = con.sql(
            f"SELECT {select} FROM _mms "
            f"WHERE c1 = '{s.group}' AND c2 = '{s.table}' AND c3 = '{s.version}'"
        )
        out[s] = rel
    return out
