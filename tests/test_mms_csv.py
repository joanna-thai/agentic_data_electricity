from pathlib import Path

from cleanhours.mms_csv import read_sections, scan_sections

SAMPLE = """C,SETP.WORLD,DVD_TEST,AEMO,PUBLIC,2024/07/01,00:00:00,1,MONTHLY_ARCHIVE,1
I,DISPATCH,PRICE,4,SETTLEMENTDATE,REGIONID,RRP
D,DISPATCH,PRICE,4,"2024/06/01 00:05:00",NSW1,50.1
D,DISPATCH,PRICE,4,"2024/06/01 00:05:00",SA1,-12
I,DISPATCH,PRICE,5,SETTLEMENTDATE,REGIONID,RRP,PRICE_STATUS
D,DISPATCH,PRICE,5,"2024/06/01 00:10:00",NSW1,55,FIRM
I,MARKET_NOTICE,MARKETNOTICEDATA,1,NOTICEID,REASON
D,MARKET_NOTICE,MARKETNOTICEDATA,1,7,"line one
line two, with a comma"
C,"END OF REPORT",7
"""


def _write(tmp_path: Path) -> Path:
    p = tmp_path / "sample.csv"
    p.write_text(SAMPLE)
    return p


def test_scan_finds_every_section_and_version(tmp_path):
    secs = scan_sections(_write(tmp_path))
    assert [s.key for s in secs] == [
        "DISPATCH.PRICE.v4",
        "DISPATCH.PRICE.v5",
        "MARKET_NOTICE.MARKETNOTICEDATA.v1",
    ]
    assert secs[1].columns == ("SETTLEMENTDATE", "REGIONID", "RRP", "PRICE_STATUS")


def test_each_section_uses_its_own_header(tmp_path):
    out = read_sections(_write(tmp_path), parallel=False)
    by_key = {s.key: rel for s, rel in out.items()}
    v4 = by_key["DISPATCH.PRICE.v4"].fetchall()
    assert v4 == [("2024/06/01 00:05:00", "NSW1", "50.1"), ("2024/06/01 00:05:00", "SA1", "-12")]
    v5 = by_key["DISPATCH.PRICE.v5"].fetchall()
    assert v5 == [("2024/06/01 00:10:00", "NSW1", "55", "FIRM")]


def test_quoted_newlines_survive(tmp_path):
    out = read_sections(_write(tmp_path), parallel=False)
    rel = next(r for s, r in out.items() if s.table == "MARKETNOTICEDATA")
    ((notice_id, reason),) = rel.fetchall()
    assert notice_id == "7"
    assert reason == "line one\nline two, with a comma"
