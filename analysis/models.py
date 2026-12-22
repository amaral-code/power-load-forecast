"""Two simple rules, a linear model and LightGBM. All of them see only what was known at the origin."""

import lightgbm as lgb
import numpy as np
import pandas as pd

CALENDAR = ["hour", "weekday", "weekend", "season", "holiday", "bridge", "year_end"]
RECENT = ["week_ago_r", "typical_r", "last_day_r", "last_level_r", "week_level_r"]
HEAT = ["temp", "temp_day", "temp_max", "temp_3h", "temp_before"]
PARAMS = {"objective": "l1", "learning_rate": 0.05, "num_leaves": 63, "min_child_samples": 60, "feature_fraction": 0.7, "bagging_fraction": 0.8, "bagging_freq": 1,
          "verbose": -1, "seed": 1, "deterministic": True, "force_row_wise": True, "num_threads": 6}
ROUNDS = 500
LEADS = list(range(1, 8))
CHOSEN = "mix"  # average of linear and boosted: the best of the three from June to November 2025, before the test began
CALIBRATION, FIRST, LAST = "2025-09-01", "2025-12-01", "2026-11-30"  # the rolling test starts in FIRST; the months before calibrate the first bands


def prepare(d: pd.DataFrame) -> pd.DataFrame:
    """Loads become a ratio to the average of the last 28 days, because trees cannot follow growth."""
    d = d.dropna(subset=["month_level", "typical", "week_ago"]).copy()
    for c in ("week_ago", "typical", "last_day", "last_level", "week_level"):
        d[f"{c}_r"] = d[c] / d.month_level
    d["target"] = d.load / d.month_level
    d["area_code"] = d.area.map({"SE": 0, "S": 1, "NE": 2, "N": 3})
    return d


def same_hour_last_week(d: pd.DataFrame) -> np.ndarray:
    return d.week_ago.to_numpy()


def four_week_average(d: pd.DataFrame) -> np.ndarray:
    """Average of the same weekday and hour in the last four weeks, without holidays."""
    return d.typical.to_numpy()


def boosted(train: pd.DataFrame, test: pd.DataFrame, heat: bool = True) -> np.ndarray:
    columns = ["area_code", *CALENDAR, *RECENT, *(HEAT if heat else [])]
    model = lgb.train(PARAMS, lgb.Dataset(train[columns], train.target, categorical_feature=["area_code"]), ROUNDS)
    return model.predict(test[columns]) * test.month_level.to_numpy()


def design(d: pd.DataFrame) -> pd.DataFrame:
    x = pd.DataFrame({"typical": d.typical_r, "recent": d.last_level_r, "week": d.week_level_r, "week_ago": d.week_ago_r, "holiday": d.holiday, "bridge": d.bridge, "year_end": d.year_end,
                      "holiday_weekend": d.holiday * d.weekend, "season": d.season, "cool": d.temp_day, "hot": (d.temp_day - 22).clip(lower=0), "hot_now": (d.temp_3h - 26).clip(lower=0),
                      "hot_before": (d.temp_before - 22).clip(lower=0)})
    for k in range(1, 7):
        x[f"weekday_{k}"] = (d.weekday == k).astype(float)
    return x.astype(float).assign(const=1.0)


def linear(train: pd.DataFrame, test: pd.DataFrame, enough: int = 60) -> np.ndarray:
    """One least-squares regression for each area and hour.

    It must not extrapolate: a heat variable with few cases (above 26 °C at 7 a.m.) is left out, and the inputs of the forecast
    stay inside the range seen in training.
    """
    out = pd.Series(np.nan, index=test.index)
    groups = dict(list(train.groupby(["area", "hour"])))
    for key, part in test.groupby(["area", "hour"]):
        g = groups[key].dropna(subset=["temp_before"])
        x, y = design(g), g.target
        x = x[np.isfinite(x).all(axis=1)]
        x = x.drop(columns=[c for c in ("hot", "hot_now", "hot_before") if (x[c] > 0).sum() < min(enough, len(x) // 10)])
        # lstsq and not a plain inverse: in the North it is never below 22 °C, so two of the temperature columns say the same thing
        weights = np.linalg.lstsq(x.to_numpy(), y[x.index].to_numpy(), rcond=1e-10)[0]
        new = design(part)[x.columns].clip(x.min(), x.max(), axis=1)
        out[part.index] = new.to_numpy() @ weights * part.month_level
    return out.to_numpy()


def backtest(d: pd.DataFrame, first: str, last: str, models: dict) -> pd.DataFrame:
    """On the first day of each month every model learns again with the days before it."""
    out = []
    for month in pd.date_range(pd.Timestamp(first).replace(day=1), last, freq="MS"):
        for lead, g in d.groupby("lead"):
            known = month - pd.Timedelta(days=lead - 1)  # the first forecast of the month was made `lead` days before
            train = g[(g.day < known) & g.target.notna()]
            test = g[(g.day >= max(month, pd.Timestamp(first))) & (g.day < month + pd.offsets.MonthBegin()) & (g.day <= last)]
            if len(test):
                out.append(test[["area", "time", "day", "hour", "lead", "load", "holiday", "temp_max"]].assign(**{name: f(train, test) for name, f in models.items()}))
    return pd.concat(out, ignore_index=True)
