"""Errors, intervals, what heat does to the peak and what an error costs."""

import numpy as np
import pandas as pd
import statsmodels.api as sm

from analysis.features import AREAS, days_off
from extract.sources import CITIES

BLOCKS = {"night": range(0, 6), "morning": range(6, 12), "afternoon": range(12, 18), "evening": range(18, 24)}
BLOCK = {h: b for b, hours in BLOCKS.items() for h in hours}


def mape(b: pd.DataFrame, model: str) -> float:
    return float((100 * (b[model] / b.load - 1).abs()).mean())


def by_area_first(b: pd.DataFrame, model: str) -> float:
    """Average of the four areas, each with the same weight."""
    return float(np.mean([mape(g, model) for _, g in b.groupby("area")]))


def improvement(b: pd.DataFrame, model: str, base: str, repeats: int = 2000) -> dict:
    """Difference in MAPE with a 95% interval. Whole weeks are drawn, because errors of close hours are alike."""
    e = pd.DataFrame({"week": b.day.dt.to_period("W-SUN").dt.start_time, "area": b.area, "gain": 100 * ((b[base] / b.load - 1).abs() - (b[model] / b.load - 1).abs())})
    weekly = e.groupby(["week", "area"]).gain.mean().unstack().mean(axis=1).to_numpy()
    size = e.groupby("week").gain.size().to_numpy()
    pick = np.random.default_rng(1).integers(0, len(weekly), (repeats, len(weekly)))
    draws = (weekly[pick] * size[pick]).sum(axis=1) / size[pick].sum(axis=1)
    return {"gain": by_area_first(b, base) - by_area_first(b, model), "low": float(np.quantile(draws, 0.025)), "high": float(np.quantile(draws, 0.975))}


def intervals(b: pd.DataFrame, model: str, share: float = 0.8, window: int = 90) -> pd.DataFrame:
    """Band from the forecasting errors of the 90 days before each month, by area, lead and part of the day."""
    d = b[["area", "day", "hour", "lead", "load", model]].copy()
    d["block"], d["ratio"], d["month"] = d.hour.map(BLOCK), d.load / d[model], d.day.dt.to_period("M").dt.start_time
    keys, tail = ["area", "lead", "block"], (1 - share) / 2
    out = []
    for month, part in d.groupby("month"):
        known = month - pd.to_timedelta(d.lead - 1, unit="D")  # errors already seen when the first forecast of the month was made
        past = d[(d.day < known) & (d.day >= known - pd.Timedelta(days=window))]
        if past.day.nunique() >= window - 1:
            q = past.groupby(keys).ratio.quantile([tail, 1 - tail]).unstack().set_axis(["q_low", "q_high"], axis=1).reset_index()
            out.append(part.reset_index().merge(q, on=keys).set_index("index"))
    r = pd.concat(out)
    return b.join(pd.DataFrame({"low": r[model] * r.q_low, "high": r[model] * r.q_high}))


def measured_heat(measured: pd.DataFrame) -> pd.DataFrame:
    """Highest temperature of the day in each area, average of the cities weighted by population. Days with stations that failed are left out."""
    d = measured.assign(day=measured.time.dt.normalize())
    top = d.groupby(["city", "day"]).temperature.agg(["max", "size"]).query("size >= 20")["max"].reset_index()
    top["area"], top["w"] = top.city.map(lambda c: CITIES[c][0]), top.city.map(lambda c: CITIES[c][4])
    total = {a: sum(v[4] for v in CITIES.values() if v[0] == a) for a in AREAS}
    g = top.assign(tw=top["max"] * top.w).groupby(["area", "day"])[["tw", "w"]].sum()
    g = g[g.w >= 0.6 * g.index.get_level_values("area").map(total)]
    return (g.tw / g.w).rename("heat").reset_index()


def heat_effect(load: pd.DataFrame, measured: pd.DataFrame, area: str, comfort: float = 25) -> dict:
    """Daily peak explained by growth, weekday, holidays and degrees above 25 °C, on the day and on the day before. Newey-West errors."""
    peak = load[load.area == area].groupby(load.time.dt.normalize()).load.max()
    heat = measured_heat(measured).query("area == @area").set_index("day").heat
    d = pd.DataFrame({"peak": peak, "heat": heat}).dropna()
    off = days_off(d.index[0], d.index[-1]).reindex(d.index)
    above = (d.heat - comfort).clip(lower=0)
    x = pd.DataFrame({"trend": (d.index - d.index[0]).days / 365.25, "above": above, "above_before": above.shift(1).fillna(0), "cool": (comfort - d.heat).clip(lower=0),
                      "holiday": off.holiday, "bridge": off.bridge, "year_end": off.year_end}, index=d.index)
    for k in range(1, 7):
        x[f"weekday_{k}"] = (d.index.day_of_week == k).astype(float)
    x = x.loc[:, x.nunique() > 1]
    m = sm.OLS(np.log(d.peak.astype(float)), sm.add_constant(x.astype(float))).fit(cov_type="HAC", cov_kwds={"maxlags": 14})
    test = m.t_test("above + above_before = 0")
    per_degree, (low, high) = float(np.ravel(test.effect)[0]), np.ravel(test.conf_int())
    top = d.peak.nlargest(20).index
    typical = float(d.peak[d.index >= d.index[-1] - pd.Timedelta(days=364)].median())
    return {"percent_per_degree": 100 * per_degree, "low": 100 * float(low), "high": 100 * float(high), "mw_per_degree": typical * per_degree, "days": len(d),
            "heat_on_top20": float(d.heat[top].mean()), "heat_median": float(d.heat.median()),
            "share_of_top20": 100 * float(1 - np.exp(-(m.params["above"] * x.above[top] + m.params["above_before"] * x.above_before[top])).mean())}


def cost_of_error(b: pd.DataFrame, cost: pd.DataFrame, model: str) -> float:
    """Energy missed times its cost in that hour, R$ million in the period: what is exposed to the spot market."""
    d = b.merge(cost, on=["area", "time"])
    return float(((d[model] - d.load).abs() * d.cost).sum() / 1e6)
