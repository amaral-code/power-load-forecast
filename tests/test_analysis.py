"""No information from the future, and planted answers that the method must find."""

import numpy as np
import pandas as pd
import pytest

from analysis import evaluate as ev
from analysis import features, models
from extract.sources import CITIES

DAYS = pd.date_range("2025-01-01", periods=150)


@pytest.fixture(scope="module")
def invented() -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(3)
    t = pd.date_range(DAYS[0], periods=24 * len(DAYS), freq="h")
    warm = np.asarray(24 + np.repeat(np.cumsum(rng.normal(0, 1.2, len(DAYS))).clip(-6, 9), 24) + 4 * np.sin((t.hour - 8) / 24 * 2 * np.pi))
    load = []
    for a, size in (("SE", 40000), ("S", 12000), ("NE", 13000), ("N", 7000)):
        shape = 1 + 0.15 * np.sin((t.hour - 9) / 24 * 2 * np.pi) - 0.12 * (t.day_of_week >= 5)
        load.append(pd.DataFrame({"area": a, "time": t, "load": size * shape * (1 + 0.02 * np.clip(warm - 25, 0, None)) * rng.normal(1, 0.004, len(t))}))
    temp = pd.concat([pd.DataFrame({"city": c, "time": t, **{f"d{k}": warm + k * 0.01 for k in range(1, 8)}}) for c in CITIES])
    return pd.concat(load, ignore_index=True), temp


@pytest.mark.parametrize("lead", [1, 3, 7])
def test_nothing_after_the_origin_is_used(invented, lead):
    load, temp = invented
    target = DAYS[100]
    origin_end = target - pd.Timedelta(days=lead - 1)  # first hour that nobody knew
    columns = ["week_ago", "typical", "last_day", "last_level", "week_level", "month_level", "temp", "temp_day", "temp_before"]
    a = features.build(load, temp, [lead]).query("day == @target")[columns]
    changed = load.assign(load=load.load.where(load.time < origin_end, 1.0))
    other = temp.copy()
    other[[f"d{k}" for k in range(1, 8) if k != lead]] = -99.0
    b = features.build(changed, other, [lead]).query("day == @target")[columns]
    pd.testing.assert_frame_equal(a, b)
    assert a.notna().all().all()


def test_training_stops_before_the_first_origin(invented):
    load, temp = invented
    d = models.prepare(features.build(load, temp, [1, 7]))
    seen = []
    models.backtest(d, "2025-05-01", "2025-05-20", {"x": lambda train, test: seen.append((train.day.max(), int(test.lead.iloc[0]))) or test.load.to_numpy()})
    assert {lead: last for last, lead in seen} == {1: pd.Timestamp("2025-04-30"), 7: pd.Timestamp("2025-04-24")}


def test_models_beat_the_simple_rule_when_heat_matters(invented):
    load, temp = invented
    d = models.prepare(features.build(load, temp, [1]))
    train, test = d[d.day < "2025-05-01"], d[d.day >= "2025-05-01"]
    error = {n: np.abs(v / test.load - 1).mean() for n, v in {"rule": models.same_hour_last_week(test), "linear": models.linear(train, test), "boosted": models.boosted(train, test)}.items()}
    assert error["linear"] < 0.5 * error["rule"] and error["boosted"] < 0.7 * error["rule"]


def test_holidays():
    off = features.days_off(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-12-31"))
    for day in ("2026-02-17", "2026-04-03", "2026-06-04", "2026-09-07", "2026-12-25"):  # Carnival, Good Friday, Corpus Christi, Independence, Christmas
        assert off.holiday[day] == 1, day
    assert off.bridge["2026-06-05"] == 1 and off.holiday["2026-08-12"] == 0


def test_band_has_the_promised_coverage_and_ignores_the_future():
    rng = np.random.default_rng(5)
    b = pd.DataFrame([(a, d, h, 1) for a in ("SE", "S") for d in pd.date_range("2025-01-01", "2025-12-31") for h in range(24)], columns=["area", "day", "hour", "lead"])
    b["m"], b["load"] = 100.0, 100 * rng.normal(1, 0.03, len(b))
    out = ev.intervals(b, "m").dropna(subset=["low"])
    assert out.day.min() == pd.Timestamp("2025-04-01")
    assert ((out.load >= out.low) & (out.load <= out.high)).mean() == pytest.approx(0.8, abs=0.02)
    later = b.assign(load=b.load.where(b.day < "2025-06-01", 500.0))
    may = out[out.day.dt.month == 5]
    pd.testing.assert_series_equal(ev.intervals(later, "m").loc[may.index, "low"], may.low)


def test_heat_effect_finds_three_percent():
    rng = np.random.default_rng(7)
    t = pd.date_range("2024-01-01", periods=24 * 700, freq="h")
    day = np.repeat(26 + 6 * rng.random(700) - 2, 24)
    warm = day + 5 * np.sin((t.hour - 8) / 24 * 2 * np.pi)
    top = pd.Series(warm).groupby(t.normalize()).transform("max").to_numpy()
    load = pd.DataFrame({"area": "S", "time": t, "load": 10000 * np.exp(0.03 * np.clip(top - 25, 0, None)) * rng.normal(1, 0.002, len(t))})
    measured = pd.concat([pd.DataFrame({"city": c, "time": t, "temperature": warm}) for c, v in CITIES.items() if v[0] == "S"])
    r = ev.heat_effect(load, measured, "S")
    assert r["percent_per_degree"] == pytest.approx(3, abs=0.1) and r["low"] < 3 < r["high"] + 0.05


def test_cost_of_error():
    t = pd.date_range("2026-01-01", periods=2, freq="h")
    b = pd.DataFrame({"area": "SE", "time": t, "load": [100.0, 100.0], "m": [110.0, 95.0]})
    assert ev.cost_of_error(b, pd.DataFrame({"area": "SE", "time": t, "cost": [200.0, 100.0]}), "m") == pytest.approx(2500 / 1e6)
