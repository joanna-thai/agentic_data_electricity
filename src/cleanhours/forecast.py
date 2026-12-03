"""Next-day hourly price forecast, backtested on rolling monthly origins.

Setting: at the end of day D-1 we forecast all 24 NEM-clock hours of day D, for every
region. Only information available by then is used (lags of at least 24 hours).

Models compared on the out-of-sample test year (config ``forecast.test_*``):

* ``naive_24``  - same hour yesterday (the baseline the README quotes)
* ``naive_168`` - same hour last week
* ``mean_7d``   - mean of the same hour over the last 7 days
* ``gbm``       - scikit-learn HistGradientBoosting with absolute-error loss, so it
  optimises MAE directly. Refit at the start of every test month on all earlier data
  (expanding window), so no fold ever sees its own future.

MAE is reported on all hours and on hours below $300/MWh, because a handful of cap-price
hours dominate any average and no day-ahead model can see a generator trip coming.
"""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .config import load_config, month_range, paths

FEATURES = [
    "region_code",
    "hour",
    "dow",
    "month",
    "is_weekend",
    "lag_24",
    "lag_48",
    "lag_168",
    "mean_7d",
    "d1_mean",
    "d1_max",
    "d1_min",
    "d1_std",
    "d1_demand",
    "d1_wind",
    "d1_solar",
    "d1_renew",
    "d7_negative_share",
]


def load_hourly() -> pd.DataFrame:
    con = duckdb.connect(str(paths().warehouse), read_only=True)
    df = con.sql(
        """
        select region_id, hour_start_nem, nem_date, nem_hour, price_per_mwh, demand_mw,
               wind_mw, solar_mw, renewable_share
        from fct_region_hourly
        order by region_id, hour_start_nem
        """
    ).df()
    con.close()
    return df


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["region_id", "hour_start_nem"]).copy()
    regions = sorted(df["region_id"].unique())
    df["region_code"] = df["region_id"].map({r: i for i, r in enumerate(regions)})
    ts = df["hour_start_nem"]
    df["hour"] = ts.dt.hour
    df["dow"] = ts.dt.dayofweek
    df["month"] = ts.dt.month
    df["is_weekend"] = (df["dow"] >= 5).astype(int)

    g = df.groupby("region_id", group_keys=False)
    p = g["price_per_mwh"]
    df["lag_24"] = p.shift(24)
    df["lag_48"] = p.shift(48)
    df["lag_168"] = p.shift(168)
    df["mean_7d"] = sum(p.shift(24 * k) for k in range(1, 8)) / 7
    df["d1_demand"] = g["demand_mw"].shift(24)
    df["d1_wind"] = g["wind_mw"].shift(24)
    df["d1_solar"] = g["solar_mw"].shift(24)
    df["d1_renew"] = g["renewable_share"].shift(24)

    # Whole-of-yesterday statistics, the same for every hour of day D.
    daily = (
        df.groupby(["region_id", "nem_date"])["price_per_mwh"]
        .agg(d1_mean="mean", d1_max="max", d1_min="min", d1_std="std", neg=lambda s: (s < 0).mean())
        .reset_index()
        .sort_values(["region_id", "nem_date"])
    )
    daily["d7_negative_share"] = daily.groupby("region_id")["neg"].transform(
        lambda s: s.rolling(7, min_periods=1).mean()
    )
    for c in ["d1_mean", "d1_max", "d1_min", "d1_std", "d7_negative_share"]:
        daily[c] = daily.groupby("region_id")[c].shift(1)
    df = df.merge(daily.drop(columns="neg"), on=["region_id", "nem_date"], how="left")
    return df


def _mae(y, yhat) -> float:
    m = ~(np.isnan(y) | np.isnan(yhat))
    return float(np.mean(np.abs(y[m] - yhat[m])))


def run() -> pd.DataFrame:
    cfg = load_config()["forecast"]
    df = build_features(load_hourly()).dropna(subset=["lag_168", "d1_mean"])
    test_months = month_range(cfg["test_start"], cfg["test_end"])
    preds = []
    for m in test_months:
        start = pd.Timestamp(f"{m}-01")
        end = start + pd.offsets.MonthBegin(1)
        train = df[df["hour_start_nem"] < start]
        test = df[(df["hour_start_nem"] >= start) & (df["hour_start_nem"] < end)].copy()
        model = HistGradientBoostingRegressor(
            loss="absolute_error",
            learning_rate=0.05,
            max_iter=600,
            max_leaf_nodes=63,
            min_samples_leaf=40,
            l2_regularization=1.0,
            categorical_features=[0],
            random_state=7,
        )
        model.fit(train[FEATURES], train["price_per_mwh"])
        test["pred_gbm"] = model.predict(test[FEATURES])
        preds.append(test)
    pred = pd.concat(preds, ignore_index=True)
    pred["pred_naive_24"] = pred["lag_24"]
    pred["pred_naive_168"] = pred["lag_168"]
    pred["pred_mean_7d"] = pred["mean_7d"]

    out = paths().outputs
    out.mkdir(exist_ok=True)
    pred[
        [
            "region_id",
            "hour_start_nem",
            "price_per_mwh",
            "pred_gbm",
            "pred_naive_24",
            "pred_naive_168",
            "pred_mean_7d",
        ]
    ].to_parquet(out / "forecast_predictions.parquet", index=False)

    rows = []
    models = ["naive_24", "naive_168", "mean_7d", "gbm"]
    for region, g in [("ALL", pred), *pred.groupby("region_id")]:
        y = g["price_per_mwh"].to_numpy()
        calm = y < 300
        base = _mae(y, g["pred_naive_24"].to_numpy())
        base_calm = _mae(y[calm], g["pred_naive_24"].to_numpy()[calm])
        for mdl in models:
            yhat = g[f"pred_{mdl}"].to_numpy()
            mae = _mae(y, yhat)
            mae_calm = _mae(y[calm], yhat[calm])
            rows.append(
                {
                    "region_id": region,
                    "model": mdl,
                    "n_hours": int(len(y)),
                    "mae": round(mae, 2),
                    "mae_below_300": round(mae_calm, 2),
                    "improvement_vs_naive_24_pct": round(100 * (1 - mae / base), 1),
                    "improvement_vs_naive_24_below_300_pct": round(
                        100 * (1 - mae_calm / base_calm), 1
                    ),
                }
            )
    metrics = pd.DataFrame(rows)
    metrics.to_csv(out / "forecast_metrics.csv", index=False)
    return metrics
