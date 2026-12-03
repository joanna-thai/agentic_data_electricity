"""Home battery and EV charging backtests on 5-minute wholesale prices.

Battery strategies (13.5 kWh / 5 kW by default, see config/project.yml):

* ``lp_perfect``  - linear programme over a whole financial year with perfect foresight
  of prices. An upper bound on what arbitrage could ever earn.
* ``lp_naive``    - each day, solve the LP on *yesterday's* prices, then settle at today's
  real prices. A realistic, forecast-driven operator using the seasonal-naive forecast.
* ``lp_forecast`` - same, using the gradient-boosted day-ahead forecast (test year only).
* ``night_rule``  - charge from midnight at full power, discharge 17:00-21:00 local.
* ``solar_soak``  - charge 10:00-15:00 local, discharge 17:00-22:00 local.

Revenue is wholesale arbitrage: sum(price x (discharge - charge)) at the regional price.
It is *not* a retail bill saving: households on a flat or time-of-use tariff never see
these prices. Only a wholesale pass-through tariff (or a VPP that shares the margin) does.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb
import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, diags, hstack, identity, vstack

from .config import load_config, paths

DT_H = 5 / 60  # one dispatch interval in hours


@dataclass(frozen=True)
class Battery:
    capacity_kwh: float = 13.5
    power_kw: float = 5.0
    round_trip_efficiency: float = 0.90
    max_cycles_per_day: float = 1.0
    degradation_cost_per_mwh: float = 0.0

    @property
    def eta(self) -> float:
        """One-way efficiency, split evenly between charging and discharging."""
        return float(np.sqrt(self.round_trip_efficiency))

    @classmethod
    def from_config(cls, **overrides) -> Battery:
        b = load_config()["battery"]
        kw = {
            "capacity_kwh": b["capacity_kwh"],
            "power_kw": b["power_kw"],
            "round_trip_efficiency": b["round_trip_efficiency"],
            "max_cycles_per_day": b["max_cycles_per_day"],
            "degradation_cost_per_mwh": b["degradation_cost_per_mwh"],
        }
        kw.update(overrides)
        return cls(**kw)


# --------------------------------------------------------------------------------------
# LP
# --------------------------------------------------------------------------------------


def solve_lp(
    prices: np.ndarray,
    bat: Battery,
    day_index: np.ndarray | None = None,
    soc0: float = 0.0,
    soc_end_min: float | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Optimal charge / discharge schedule (kW) for a price vector ($/MWh).

    Variables per step t: charge c_t, discharge d_t, state of charge s_t (kWh).
        s_t = s_{t-1} + eta * c_t * dt - d_t * dt / eta
        0 <= c_t, d_t <= P;  0 <= s_t <= E
        sum_{t in day} d_t * dt <= cycles * E        (warranty throughput cap)
        s_T >= soc_end_min                           (don't end the horizon drained)
    Objective: maximise sum p_t * (d_t - c_t) * dt / 1000 - degradation * discharge.

    Charging and discharging in the same step is never optimal when efficiency < 1
    (it burns energy for nothing), so no binary variables are needed.
    """
    n = len(prices)
    E, P, eta = bat.capacity_kwh, bat.power_kw, bat.eta
    p = prices / 1000.0  # $/kWh
    deg = bat.degradation_cost_per_mwh / 1000.0
    # minimise -revenue
    cost = np.concatenate([p * DT_H, (-p + deg) * DT_H, np.zeros(n)])

    eye = identity(n, format="csr")
    shift = diags([np.ones(n - 1)], [-1], shape=(n, n), format="csr")
    # s_t - s_{t-1} - eta*dt*c_t + dt/eta*d_t = 0  (with s_{-1} = soc0 moved to rhs)
    A_eq = hstack([-eta * DT_H * eye, (DT_H / eta) * eye, eye - shift], format="csr")
    b_eq = np.zeros(n)
    b_eq[0] = soc0

    A_ub_rows, b_ub = [], []
    if day_index is not None and bat.max_cycles_per_day:
        days, inv = np.unique(day_index, return_inverse=True)
        D = csr_matrix((np.full(n, DT_H), (inv, np.arange(n))), shape=(len(days), n))
        A_ub_rows.append(hstack([csr_matrix((len(days), n)), D, csr_matrix((len(days), n))]))
        b_ub.append(np.full(len(days), bat.max_cycles_per_day * E))
    if soc_end_min is not None:
        row = csr_matrix(([-1.0], ([0], [3 * n - 1])), shape=(1, 3 * n))
        A_ub_rows.append(row)
        b_ub.append(np.array([-soc_end_min]))
    A_ub = vstack(A_ub_rows, format="csr") if A_ub_rows else None
    b_ub_arr = np.concatenate(b_ub) if b_ub else None

    bounds = [(0, P)] * (2 * n) + [(0, E)] * n
    res = linprog(
        cost, A_ub=A_ub, b_ub=b_ub_arr, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs"
    )
    if res.status != 0:
        raise RuntimeError(f"LP failed: {res.message}")
    x = res.x
    return x[:n], x[n : 2 * n], x[2 * n :]


def run_lp_rolling(
    prices_actual: np.ndarray, prices_forecast: np.ndarray, days: np.ndarray, bat: Battery
) -> tuple[np.ndarray, np.ndarray]:
    """Day-by-day LP on forecast prices, carrying SOC over; settled on actual prices.

    Each day's plan must end with at least the charge it started with, so the operator
    can't borrow energy from tomorrow.
    """
    c_all = np.zeros_like(prices_actual)
    d_all = np.zeros_like(prices_actual)
    soc = 0.0
    for day in np.unique(days):
        idx = np.flatnonzero(days == day)
        fc = prices_forecast[idx]
        if np.isnan(fc).any():
            continue
        c, d, s = solve_lp(
            fc, bat, day_index=np.zeros(len(idx), dtype=int), soc0=soc, soc_end_min=soc
        )
        c_all[idx], d_all[idx] = c, d
        soc = s[-1]
    return c_all, d_all


# --------------------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------------------


def simulate_rule(
    local_hour: np.ndarray, charge_hours: set[int], discharge_hours: set[int], bat: Battery
) -> tuple[np.ndarray, np.ndarray]:
    """Time-of-day rule: full power in the given local hours, respecting SOC limits."""
    n = len(local_hour)
    c = np.zeros(n)
    d = np.zeros(n)
    soc = 0.0
    E, P, eta = bat.capacity_kwh, bat.power_kw, bat.eta
    for t in range(n):
        h = local_hour[t]
        if h in charge_hours and soc < E:
            kw = min(P, (E - soc) / (eta * DT_H))
            c[t] = kw
            soc += eta * kw * DT_H
        elif h in discharge_hours and soc > 0:
            kw = min(P, soc * eta / DT_H)
            d[t] = kw
            soc -= kw * DT_H / eta
    return c, d


RULES = {
    "night_rule": ({0, 1, 2, 3, 4, 5}, {17, 18, 19, 20}),
    "solar_soak": ({10, 11, 12, 13, 14}, {17, 18, 19, 20, 21}),
}


# --------------------------------------------------------------------------------------
# Data + reporting
# --------------------------------------------------------------------------------------


def load_prices() -> pd.DataFrame:
    con = duckdb.connect(str(paths().warehouse), read_only=True)
    df = con.sql(
        """
        select region_id, fy, interval_start, local_start, local_hour,
               cast(local_start as date) as local_date, price_per_mwh,
               carbon_intensity_kg_per_mwh
        from fct_region_interval
        order by region_id, interval_start
        """
    ).df()
    con.close()
    return df


def _settle(prices: np.ndarray, c: np.ndarray, d: np.ndarray, bat: Battery) -> dict:
    revenue = float(np.sum(prices * (d - c)) * DT_H / 1000)
    discharged = float(d.sum() * DT_H)
    return {
        "revenue_aud": revenue - bat.degradation_cost_per_mwh * discharged / 1000,
        "gross_arbitrage_aud": revenue,
        "energy_charged_kwh": float(c.sum() * DT_H),
        "energy_discharged_kwh": discharged,
        "equivalent_cycles": discharged / bat.capacity_kwh,
    }


def _naive_forecast(df: pd.DataFrame) -> np.ndarray:
    """Same 5-minute interval yesterday (288 steps back on the NEM clock)."""
    return df["price_per_mwh"].shift(288).to_numpy()


def _model_forecast(df: pd.DataFrame) -> np.ndarray | None:
    """Hourly day-ahead forecast from forecast.py, spread over its twelve 5-min steps."""
    f = paths().outputs / "forecast_predictions.parquet"
    if not f.exists():
        return None
    fc = pd.read_parquet(f)
    fc = fc[fc["region_id"] == df["region_id"].iloc[0]][["hour_start_nem", "pred_gbm"]]
    hour = df["interval_start"].dt.floor("h")
    return hour.map(fc.set_index("hour_start_nem")["pred_gbm"]).to_numpy(dtype=float)


def backtest_region_year(df: pd.DataFrame, bat: Battery, strategies: list[str]) -> list[dict]:
    prices = df["price_per_mwh"].to_numpy()
    nem_day = df["interval_start"].dt.floor("D").to_numpy()
    rows = []
    key = {"region_id": df["region_id"].iloc[0], "fy": int(df["fy"].iloc[0])}
    for s in strategies:
        if s == "lp_perfect":
            c, d, _ = solve_lp(prices, bat, day_index=nem_day)
        elif s == "lp_naive":
            c, d = run_lp_rolling(prices, _naive_forecast(df), nem_day, bat)
        elif s == "lp_forecast":
            fc = _model_forecast(df)
            if fc is None or np.isnan(fc).mean() > 0.5:
                continue
            c, d = run_lp_rolling(prices, fc, nem_day, bat)
        elif s in RULES:
            ch, dh = RULES[s]
            c, d = simulate_rule(df["local_hour"].to_numpy(), ch, dh, bat)
        else:
            raise ValueError(s)
        rows.append({**key, "strategy": s, **_settle(prices, c, d, bat)})
    return rows


def ev_backtest(df: pd.DataFrame) -> list[dict]:
    """Annual wholesale cost and emissions of charging an EV, by strategy."""
    cfg = load_config()["ev"]
    need, kw = cfg["daily_kwh"], cfg["charger_kw"]
    plug, depart = cfg["plug_in_hour"], cfg["depart_hour"]
    step_kwh = kw * DT_H
    df = df.copy()
    # Each charging session runs from plug-in (evening) to departure (next morning).
    shifted = df["local_start"] - pd.Timedelta(hours=depart)
    df["session"] = shifted.dt.floor("D")
    in_window = (df["local_hour"] >= plug) | (df["local_hour"] < depart)
    out = {
        "plug_in_now": [0.0, 0.0],
        "smart_cheapest": [0.0, 0.0],
        "smart_cleanest": [0.0, 0.0],
        "daytime_solar": [0.0, 0.0],
    }
    n_sessions = 0
    for _, g in df.groupby("session", sort=False):
        w = g[in_window.loc[g.index]]
        if len(w) * step_kwh < need:
            continue
        n_sessions += 1
        n_steps = int(np.ceil(need / step_kwh))
        last = need - (n_steps - 1) * step_kwh
        weights = np.full(n_steps, step_kwh)
        weights[-1] = last

        def tally(sel: pd.DataFrame, name: str, weights=weights) -> None:
            p = sel["price_per_mwh"].to_numpy()
            ci = sel["carbon_intensity_kg_per_mwh"].fillna(0).to_numpy()
            out[name][0] += float(np.sum(p * weights) / 1000)
            out[name][1] += float(np.sum(ci * weights) / 1000)

        ordered = w.sort_values("local_start")
        tally(ordered.iloc[:n_steps], "plug_in_now")
        tally(w.nsmallest(n_steps, "price_per_mwh"), "smart_cheapest")
        tally(w.nsmallest(n_steps, "carbon_intensity_kg_per_mwh"), "smart_cleanest")
        day = g[(g["local_hour"] >= 10) & (g["local_hour"] < 15)]
        if len(day) >= n_steps:
            tally(day.nsmallest(n_steps, "price_per_mwh"), "daytime_solar")
    key = {"region_id": df["region_id"].iloc[0], "fy": int(df["fy"].iloc[0])}
    scale = 365.0 / max(n_sessions, 1)
    return [
        {
            **key,
            "strategy": k,
            "annual_cost_aud": v[0] * scale,
            "annual_kg_co2e": v[1] * scale,
            "sessions": n_sessions,
        }
        for k, v in out.items()
    ]


def sensitivity(df: pd.DataFrame) -> list[dict]:
    rows = []
    for rte in (0.85, 0.90, 0.95):
        for cycles in (1.0, 2.0):
            for deg in (0.0, 30.0, 60.0):
                bat = Battery.from_config(
                    round_trip_efficiency=rte,
                    max_cycles_per_day=cycles,
                    degradation_cost_per_mwh=deg,
                )
                r = backtest_region_year(df, bat, ["lp_perfect"])[0]
                rows.append(
                    {
                        **r,
                        "round_trip_efficiency": rte,
                        "max_cycles_per_day": cycles,
                        "degradation_cost_per_mwh": deg,
                    }
                )
    return rows


def run(strategy: str = "all") -> pd.DataFrame:
    strategies = (
        ["lp_perfect", "lp_forecast", "lp_naive", "night_rule", "solar_soak"]
        if strategy == "all"
        else [strategy]
    )
    bat = Battery.from_config()
    prices = load_prices()
    rows, ev_rows, sens_rows = [], [], []
    for (_, fy), df in prices.groupby(["region_id", "fy"], sort=True):
        df = df.reset_index(drop=True)
        rows += backtest_region_year(df, bat, strategies)
        if strategy == "all":
            ev_rows += ev_backtest(df)
            if fy == max(prices["fy"]):
                sens_rows += sensitivity(df)
    out = paths().outputs
    out.mkdir(exist_ok=True)
    res = pd.DataFrame(rows)
    res.to_csv(out / "battery_backtest.csv", index=False, float_format="%.2f")
    if ev_rows:
        pd.DataFrame(ev_rows).to_csv(out / "ev_backtest.csv", index=False, float_format="%.2f")
    if sens_rows:
        pd.DataFrame(sens_rows).to_csv(
            out / "battery_sensitivity.csv", index=False, float_format="%.2f"
        )
    summary = (
        res.pivot_table(
            index=["region_id"], columns="strategy", values="revenue_aud", aggfunc="mean"
        )
        .round(0)
        .reset_index()
    )
    return summary
