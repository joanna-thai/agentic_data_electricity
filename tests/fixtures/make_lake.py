"""Build a tiny synthetic Parquet lake with the same layout and quirks as the real one.

Two NEM days (2024-06-29/30) for all five regions: 5-minute prices with an intervention
duplicate, a spike, negative midday prices, SCADA for a handful of units (including a
battery charging, Basslink and a dummy unit that must be excluded), registration snapshots
and base64-encoded market notices. Used by CI to run `dbt build` without downloading.
"""

from __future__ import annotations

import base64
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REGIONS = ["NSW1", "QLD1", "VIC1", "SA1", "TAS1"]
MONTH = "2024-06"


def _write(root: Path, table: str, df: pd.DataFrame, month: str = MONTH) -> None:
    d = root / "raw" / table / f"month={month}"
    d.mkdir(parents=True, exist_ok=True)
    df.to_parquet(d / "part-0.parquet", index=False)


def build(root: Path) -> None:
    ends = pd.date_range("2024-06-29 00:05", "2024-07-01 00:00", freq="5min")
    rng = np.random.default_rng(0)
    price_rows, sum_rows = [], []
    for r_i, reg in enumerate(REGIONS):
        for t in ends:
            start = t - pd.Timedelta(minutes=5)
            h = start.hour
            p = 80 + 40 * np.sin((h - 6) / 24 * 2 * np.pi) + rng.normal(0, 5)
            if 11 <= h <= 13:
                p = -20.0  # midday negative prices
            if reg == "SA1" and start.day == 30 and h == 18 and start.minute < 30:
                p = 15000.0  # a spike
            row = {
                "SETTLEMENTDATE": t,
                "RUNNO": 1,
                "REGIONID": reg,
                "INTERVENTION": 0,
                "RRP": float(p),
                "APCFLAG": 0,
                "MARKETSUSPENDEDFLAG": 0,
                "PRICE_STATUS": "FIRM",
                "LASTCHANGED": t,
            }
            price_rows.append(row)
            sum_rows.append(
                {
                    "SETTLEMENTDATE": t,
                    "RUNNO": 1,
                    "REGIONID": reg,
                    "INTERVENTION": 0,
                    "TOTALDEMAND": 1000.0 + 100 * r_i,
                    "AVAILABLEGENERATION": 2000.0,
                    "DEMANDFORECAST": 0.0,
                    "DISPATCHABLEGENERATION": 1000.0,
                    "NETINTERCHANGE": 0.0,
                    "SS_SOLAR_UIGF": 0.0,
                    "SS_WIND_UIGF": 0.0,
                    "SS_SOLAR_CLEAREDMW": 0.0,
                    "SS_WIND_CLEAREDMW": 0.0,
                    "LASTCHANGED": t,
                }
            )
    # An intervention interval: physical run (INTERVENTION=1) must be dropped for price.
    dup = dict(price_rows[10], INTERVENTION=1, RRP=99999.0)
    price_rows.append(dup)
    sum_rows.append(dict(sum_rows[10], INTERVENTION=1, TOTALDEMAND=1234.0))
    _write(root, "dispatchprice", pd.DataFrame(price_rows))
    _write(root, "dispatchregionsum", pd.DataFrame(sum_rows))

    units = [  # duid, region, gensetid, source, factor, capacity, dispatch type, output
        ("COAL1", "NSW1", "COAL1", "Black coal", "0.9", "500", "GENERATOR", 400.0),
        ("WIND1", "SA1", "WIND1", "Wind", "0", "200", "GENERATOR", 150.0),
        ("GAS1", "SA1", "GAS1", "Natural Gas (Pipeline)", "0.55", "200", "GENERATOR", 50.0),
        ("BATT1", "SA1", "BATT1", "Battery Storage", "0", "100", "BIDIRECTIONAL", -30.0),
        ("BROWN1", "VIC1", "BROWN1", "Brown coal", "1.2", "500", "GENERATOR", 450.0),
        ("HYDRO1", "TAS1", "HYDRO1", "Hydro", "0", "300", "GENERATOR", 250.0),
        ("SOLAR1", "QLD1", "SOLAR1", "Solar", "0", "300", "GENERATOR", 100.0),
        ("GAS2", "QLD1", "GAS2", "Natural Gas (Pipeline)", "3.19", "40", "GENERATOR", 20.0),
        ("BLNKVIC", "VIC1", "BLNKVIC", "", "", "600", "GENERATOR", 300.0),
        ("DG_SA1", "SA1", "DG_SA1", "", "", "3000", "GENERATOR", 0.0),
    ]
    scada = [{"SETTLEMENTDATE": t, "DUID": u[0], "SCADAVALUE": u[7]} for t in ends for u in units]
    _write(root, "dispatch_unit_scada", pd.DataFrame(scada))

    _write(
        root,
        "genunits",
        pd.DataFrame(
            [
                {
                    "GENSETID": u[2],
                    "REGISTEREDCAPACITY": u[5],
                    "MAXCAPACITY": u[5],
                    "CO2E_ENERGY_SOURCE": u[3],
                    "CO2E_EMISSIONS_FACTOR": u[4],
                    "CO2E_DATA_SOURCE": "TEST",
                    "GENSETTYPE": "GENERATOR",
                    "SNAPSHOT_MONTH": MONTH,
                }
                for u in units
            ]
        ),
    )
    _write(
        root,
        "dualloc",
        pd.DataFrame(
            [
                {
                    "EFFECTIVEDATE": "2020/01/01 00:00:00",
                    "VERSIONNO": "1",
                    "DUID": u[0],
                    "GENSETID": u[2],
                    "LASTCHANGED": "2020/01/01 00:00:00",
                    "SNAPSHOT_MONTH": MONTH,
                }
                for u in units
            ]
        ),
    )
    _write(
        root,
        "dudetailsummary",
        pd.DataFrame(
            [
                {
                    "DUID": u[0],
                    "START_DATE": "2020/01/01 00:00:00",
                    "END_DATE": "2999/12/31 00:00:00",
                    "DISPATCHTYPE": u[6],
                    "REGIONID": u[1],
                    "STATIONID": u[0],
                    "SCHEDULE_TYPE": "SCHEDULED",
                    "SNAPSHOT_MONTH": MONTH,
                }
                for u in units
            ]
        ),
    )
    _write(
        root,
        "market_price_thresholds",
        pd.DataFrame(
            [
                {
                    "EFFECTIVEDATE": "2023/07/01 00:00:00",
                    "VERSIONNO": "1",
                    "VOLL": "16600",
                    "MARKETPRICEFLOOR": "-1000",
                    "ADMINISTERED_PRICE_THRESHOLD": "1490200",
                    "SNAPSHOT_MONTH": MONTH,
                },
                {
                    "EFFECTIVEDATE": "2024/07/01 00:00:00",
                    "VERSIONNO": "1",
                    "VOLL": "17500",
                    "MARKETPRICEFLOOR": "-1000",
                    "ADMINISTERED_PRICE_THRESHOLD": "1573700",
                    "SNAPSHOT_MONTH": MONTH,
                },
            ]
        ),
    )
    body = "AEMO ELECTRICITY MARKET NOTICE\r\nActual LOR2 condition in the SA region.\r\n"
    _write(
        root,
        "marketnoticedata",
        pd.DataFrame(
            [
                {
                    "NOTICEID": "1",
                    "EFFECTIVEDATE": "2024/06/30 17:30:00",
                    "TYPEID": "RESERVE NOTICE",
                    "NOTICETYPE": "MARKET",
                    "LASTCHANGED": "2024/06/30 17:30:00",
                    "REASON": base64.b64encode(body.encode()).decode(),
                    "EXTERNALREFERENCE": "Actual LOR2 - SA region",
                    "SNAPSHOT_MONTH": MONTH,
                }
            ]
        ),
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
