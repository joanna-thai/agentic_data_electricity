import numpy as np
import pandas as pd
import pytest

from cleanhours.battery import DT_H, Battery, _settle, simulate_rule, solve_lp


def test_lp_buys_low_sells_high():
    bat = Battery(capacity_kwh=10, power_kw=120, round_trip_efficiency=1.0, max_cycles_per_day=0)
    prices = np.array([10.0, 100.0])
    c, d, s = solve_lp(prices, bat)
    # 120 kW x 5 min = 10 kWh: fill in step 1, empty in step 2.
    assert c[0] == pytest.approx(120)
    assert d[1] == pytest.approx(120)
    assert _settle(prices, c, d, bat)["revenue_aud"] == pytest.approx(10 * 90 / 1000)


def test_lp_respects_efficiency_spread():
    # Round trip 81%: buying at 90 and selling at 100 loses money, so do nothing.
    bat = Battery(capacity_kwh=10, power_kw=120, round_trip_efficiency=0.81, max_cycles_per_day=0)
    c, d, _ = solve_lp(np.array([90.0, 100.0]), bat)
    assert c.sum() == pytest.approx(0, abs=1e-6)
    assert d.sum() == pytest.approx(0, abs=1e-6)


def test_lp_soc_and_power_limits_hold():
    rng = np.random.default_rng(1)
    prices = rng.normal(80, 60, 288 * 2)
    bat = Battery()
    days = np.repeat([0, 1], 288)
    c, d, s = solve_lp(prices, bat, day_index=days)
    assert (s >= -1e-6).all() and (s <= bat.capacity_kwh + 1e-6).all()
    assert (c <= bat.power_kw + 1e-6).all() and (d <= bat.power_kw + 1e-6).all()
    for day in (0, 1):
        assert d[days == day].sum() * DT_H <= bat.max_cycles_per_day * bat.capacity_kwh + 1e-4


def test_lp_never_loses_money_with_perfect_foresight():
    rng = np.random.default_rng(2)
    prices = rng.normal(50, 200, 288)
    bat = Battery()
    c, d, _ = solve_lp(prices, bat, day_index=np.zeros(288, dtype=int))
    assert _settle(prices, c, d, bat)["revenue_aud"] >= -1e-6


def test_rule_charges_then_discharges_within_limits():
    hours = np.repeat(np.arange(24), 12)
    bat = Battery()
    c, d = simulate_rule(hours, {10, 11, 12}, {18, 19, 20}, bat)
    charged = c.sum() * DT_H * bat.eta
    assert charged == pytest.approx(bat.capacity_kwh, rel=1e-6)
    assert d.sum() * DT_H / bat.eta == pytest.approx(bat.capacity_kwh, rel=1e-6)
    assert c[hours >= 13].sum() == 0 and d[hours < 18].sum() == 0


def test_from_config_reads_yaml():
    b = Battery.from_config()
    assert b.capacity_kwh == 13.5 and b.power_kw == 5.0
    assert pd.notna(b.eta)
