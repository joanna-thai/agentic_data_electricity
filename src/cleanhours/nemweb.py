"""Crawl the NEMWEB MMSDM monthly archive.

AEMO renamed the archive files in August 2024:

* up to 2024-07: ``PUBLIC_DVD_<TABLE>_<YYYYMM>010000.zip``
* from 2024-08:  ``PUBLIC_ARCHIVE#<TABLE>#FILE<NN>#<YYYYMM>010000.zip`` (large tables
  can be split over several ``FILE`` parts)

So we never build file names by hand: we read the month's directory listing and match
the table name against both patterns. That also means a table that has disappeared
(``MARKETNOTICEDATA`` after 2024-07) shows up as "no files", not as a 404 storm.
"""

from __future__ import annotations

import re
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

import httpx

from .config import load_config

_HREF = re.compile(r'HREF="([^"]+)"', re.IGNORECASE)


def _client() -> httpx.Client:
    cfg = load_config()["nemweb"]
    return httpx.Client(
        base_url=cfg["base_url"],
        headers={"User-Agent": cfg["user_agent"]},
        timeout=httpx.Timeout(60.0, read=300.0),
        follow_redirects=True,
    )


def month_data_dir(month: str) -> str:
    y, m = month.split("-")
    root = load_config()["nemweb"]["mmsdm_path"]
    return f"{root}/{y}/MMSDM_{y}_{m}/MMSDM_Historical_Data_SQLLoader/DATA/"


@lru_cache(maxsize=128)
def list_month(month: str) -> tuple[str, ...]:
    """Return the file names (URL-decoded) in a month's DATA directory."""
    with _client() as c:
        r = _get_with_retry(c, month_data_dir(month))
    names = []
    for href in _HREF.findall(r.text):
        name = unquote(href.rsplit("/", 1)[-1])
        if name.lower().endswith(".zip"):
            names.append(name)
    return tuple(names)


def table_files(month: str, table: str) -> list[str]:
    """File names in ``month`` that hold ``table`` (old or new naming), sorted by part."""
    t = re.escape(table.upper())
    pat = re.compile(rf"^PUBLIC_(?:DVD_{t}_\d{{12}}|ARCHIVE#{t}#FILE\d+#\d{{12}})\.zip$", re.I)
    return sorted(n for n in list_month(month) if pat.match(n))


def download(month: str, name: str, dest: Path) -> Path:
    """Download one archive file to ``dest`` (atomic; skips if already present)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    url = month_data_dir(month) + name.replace("#", "%23")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with _client() as c:
        for attempt in range(4):
            try:
                with c.stream("GET", url) as r:
                    r.raise_for_status()
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            f.write(chunk)
                break
            except (httpx.HTTPError, OSError):
                if attempt == 3:
                    raise
                time.sleep(2**attempt)
    tmp.rename(dest)
    return dest


def _get_with_retry(c: httpx.Client, url: str) -> httpx.Response:
    for attempt in range(4):
        try:
            r = c.get(url)
            r.raise_for_status()
            return r
        except httpx.HTTPError:
            if attempt == 3:
                raise
            time.sleep(2**attempt)
    raise RuntimeError("unreachable")
