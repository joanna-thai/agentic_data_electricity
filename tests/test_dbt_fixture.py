"""Run the real dbt project on the synthetic lake and check the tricky behaviours."""

import duckdb


def _q(lake, sql):
    con = duckdb.connect(str(lake / "warehouse.duckdb"), read_only=True)
    try:
        return con.sql(sql).fetchall()
    finally:
        con.close()


def test_intervention_run_is_not_the_price(fixture_lake):
    assert _q(fixture_lake, "select max(price_per_mwh) from fct_region_interval")[0][0] < 99999


def test_local_time_conversion(fixture_lake):
    rows = dict(
        _q(
            fixture_lake,
            """
        select region_id, local_start from fct_region_interval
        where interval_end = timestamp '2024-06-30 12:05:00'""",
        )
    )
    # Winter: NSW/VIC/TAS/QLD = NEM time; SA is 30 minutes behind.
    assert str(rows["NSW1"]) == "2024-06-30 12:00:00"
    assert str(rows["SA1"]) == "2024-06-30 11:30:00"


def test_basslink_dummy_and_charging_not_counted(fixture_lake):
    ((vic,),) = _q(
        fixture_lake, "select avg(generation_mw) from fct_region_interval where region_id='VIC1'"
    )
    assert vic == 450  # BROWN1 only; BLNKVIC excluded
    ((sa_gen, sa_chg),) = _q(
        fixture_lake,
        """select avg(generation_mw), avg(storage_charging_mw)
        from fct_region_interval where region_id='SA1'""",
    )
    assert sa_gen == 200 and sa_chg == -30


def test_implausible_factor_rejected(fixture_lake):
    ((ci,),) = _q(
        fixture_lake,
        """select avg(carbon_intensity_kg_per_mwh) from fct_region_interval
        where region_id='QLD1'""",
    )
    # GAS2 publishes 3.19 t/MWh; it falls back to the gas default 0.55: 20*0.55/120 t/MWh.
    assert abs(ci - 1000 * 20 * 0.55 / 120) < 1e-6


def test_spike_event_detected(fixture_lake):
    rows = _q(
        fixture_lake,
        "select region_id, n_spike_intervals, peak_price_per_mwh from fct_price_events",
    )
    assert rows == [("SA1", 6, 15000.0)]


def test_notice_body_decoded(fixture_lake):
    ((body,),) = _q(fixture_lake, "select body from stg_market_notices")
    assert "Actual LOR2" in body and "\r" not in body
