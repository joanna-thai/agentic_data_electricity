"""Project configuration and paths.

Everything tunable lives in ``config/project.yml``. Paths can be redirected with the
``CLEANHOURS_DATA_DIR`` environment variable, which the test suite uses to point the
pipeline at a small fixture dataset.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _months(start: str, end: str) -> list[str]:
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


@dataclass(frozen=True)
class Paths:
    root: Path
    data: Path

    @property
    def raw(self) -> Path:
        return self.data / "raw"

    @property
    def downloads(self) -> Path:
        return self.data / "_downloads"

    @property
    def warehouse(self) -> Path:
        return self.data / "warehouse.duckdb"

    @property
    def outputs(self) -> Path:
        return self.root / "outputs"

    @property
    def reports(self) -> Path:
        return self.root / "reports"

    @property
    def llm_cache(self) -> Path:
        return self.root / "data" / "llm_cache"

    @property
    def eval_dir(self) -> Path:
        return self.root / "data" / "eval"


@lru_cache
def load_config() -> dict[str, Any]:
    with open(ROOT / "config" / "project.yml") as f:
        return yaml.safe_load(f)


def paths() -> Paths:
    data = Path(os.environ.get("CLEANHOURS_DATA_DIR", ROOT / "data"))
    return Paths(root=ROOT, data=data)


def window_months() -> list[str]:
    w = load_config()["window"]
    return _months(w["start"], w["end"])


def month_range(start: str, end: str) -> list[str]:
    return _months(start, end)
