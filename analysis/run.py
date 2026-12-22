"""Study with fixed dates, read from the stored rolling test. Every number in the README comes from here."""

import json

import numpy as np
import pandas as pd

from analysis import evaluate as ev
from analysis.features import AREAS, days_off
from analysis.models import CHOSEN, FIRST, LAST
from extract.sources import DATA, ROOT, read

RESULTS = ROOT / "results"
FLOOR, CEILING = 57.31, 1611.04  # limits of the spot price in 2026, R$/MWh (ANEEL Dispatch 3850/2025)
HOT = 32


def load_backtest() -> pd.DataFrame:
    b = pd.read_parquet(DATA / "backtest.parquet")
    b["hour"] = b.time.dt.hour
    b["holiday"] = b.day.map(days_off(b.day.min(), b.day.max()).holiday)
    return b


def table(b: pd.DataFrame, by: str, columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame([{by: k, **{c: ev.by_area_first(g, c) for c in columns}} for k, g in b.groupby(by)])


def numbers(b: pd.DataFrame, load: pd.DataFrame, schedule: pd.DataFrame, cost: pd.DataFrame, measured: pd.DataFrame) -> dict:
    b = ev.intervals(b, CHOSEN)
    t = b[b.day >= FIRST].merge(schedule, on=["area", "time"], how="left")
    t = t.merge(ev.measured_heat(measured), on=["area", "day"], how="left")
    d1, d2, d7 = (t[t.lead == k] for k in (1, 2, 7))
    out = {"from": FIRST, "to": LAST, "hours": len(d1)}
    models = ["week_ago", "four_weeks", "linear", "boosted", CHOSEN]
    out["day"], out["week"] = {m: ev.by_area_first(d1, m) for m in [*models, "no_heat"]}, {m: ev.by_area_first(d7, m) for m in [*models, "no_heat"]}
    out["day_gain"], out["week_gain"] = ev.improvement(d1, CHOSEN, "week_ago"), ev.improvement(d7, CHOSEN, "week_ago")
    # the operator plans during the day before, without its last hours: the fair comparison is our forecast one day older
    both, older = d1.dropna(subset=["schedule"]), d2.dropna(subset=["schedule"])
    out["operator"] = {"schedule": ev.by_area_first(both, "schedule"), "ours": ev.by_area_first(both, CHOSEN), "ours_older": ev.by_area_first(older, CHOSEN),
                       "gain_older": ev.improvement(older, CHOSEN, "schedule"),
                       "schedule_bias": float(np.mean([100 * (g.schedule.sum() / g.load.sum() - 1) for _, g in both.groupby("area")])),
                       "areas": {a: {"schedule": ev.mape(g, "schedule"), "ours": ev.mape(g, CHOSEN), "ours_older": ev.mape(older[older.area == a], CHOSEN)} for a, g in both.groupby("area")}}
    se = d1[d1.area == "SE"]
    hot, mild = se[se.heat >= HOT], se[se.heat < HOT]
    out["hot_days_southeast"] = {"days": int(hot.day.nunique()), **{f"{m}_{n}": ev.mape(g, m) for n, g in (("hot", hot), ("mild", mild)) for m in ("week_ago", "no_heat", "boosted", CHOSEN)}}
    off = d1[d1.holiday == 1]
    out["holidays"] = {"days": int(off.day.nunique()), **{m: ev.by_area_first(off, m) for m in ("week_ago", CHOSEN, "schedule")}}
    out["heat"] = {a: ev.heat_effect(load[load.time <= f"{LAST} 23:00"], measured[measured.time <= f"{LAST} 23:00"], a) for a in AREAS}
    seen = t.dropna(subset=["low"])
    out["band"] = {str(k): 100 * float(((g.load >= g.low) & (g.load <= g.high)).mean()) for k, g in seen.groupby("lead")}
    price = cost.assign(cost=cost.cost.clip(FLOOR, CEILING))
    c = {m: ev.cost_of_error(d1, price, m) for m in ("week_ago", CHOSEN, "schedule")}
    energy = float(d1.merge(price, on=["area", "time"]).load.sum() / 1e6)
    out["cost"] = {**c, "energy_twh": energy, "saved_per_mwh": 1e6 * (c["week_ago"] - c[CHOSEN]) / (energy * 1e6), "average_price": float(price[price.time.between(FIRST, LAST)].cost.mean())}
    hours = table(d1, "hour", ["week_ago", CHOSEN, "schedule"])
    out["worst_hour"], out["best_hour"] = int(hours.loc[hours[CHOSEN].idxmax(), "hour"]), int(hours.loc[hours[CHOSEN].idxmin(), "hour"])
    out["worst_hour_mape"], out["best_hour_mape"] = float(hours[CHOSEN].max()), float(hours[CHOSEN].min())
    return out


def rounded(value, digits: int = 3):
    if isinstance(value, dict):
        return {k: rounded(v, digits) for k, v in value.items()}
    return round(value, digits) if isinstance(value, float) else value


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    b, schedule = load_backtest(), read("schedule")
    n = numbers(b, read("load"), schedule, read("cost"), read("measured"))
    (RESULTS / "numbers.json").write_text(json.dumps(rounded(n), indent=2) + "\n", encoding="utf-8", newline="\n")
    t = b[b.day >= FIRST].merge(schedule, on=["area", "time"], how="left")
    models = ["week_ago", "four_weeks", "linear", "boosted", CHOSEN]
    table(t, "lead", models).to_csv(RESULTS / "by_lead.csv", index=False, float_format="%.3f", lineterminator="\n")
    d1 = t[t.lead == 1]
    table(d1, "hour", [*models, "schedule"]).to_csv(RESULTS / "by_hour.csv", index=False, float_format="%.3f", lineterminator="\n")
    table(d1.assign(month=d1.day.dt.strftime("%Y-%m")), "month", [*models, "schedule"]).to_csv(RESULTS / "by_month.csv", index=False, float_format="%.3f", lineterminator="\n")
    error = 100 * (d1[CHOSEN] / d1.load - 1)
    worst = d1.assign(error=error, size=error.abs()).groupby(["area", "day"]).agg(error=("error", "mean"), size=("size", "mean"), holiday=("holiday", "max"))
    worst.nlargest(25, "size").reset_index().to_csv(RESULTS / "worst_days.csv", index=False, float_format="%.2f", lineterminator="\n")
    print(f"study written: {FIRST} to {LAST}")


if __name__ == "__main__":
    main()
