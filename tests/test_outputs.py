"""What is published must be what was calculated."""

import json
from pathlib import Path

import pandas as pd
import pytest

from analysis.models import CHOSEN
from analysis.run import load_backtest, numbers, rounded
from dashboard.build import build
from extract.sources import AREAS, read

ROOT = Path(__file__).resolve().parents[1]
N = json.loads((ROOT / "results/numbers.json").read_text(encoding="utf-8"))
README = (ROOT / "README.md").read_text(encoding="utf-8")
HOT, COST = N["hot_days_southeast"], N["cost"]


def flat(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in d.items():
        out.update(flat(v, f"{prefix}{k}.") if isinstance(v, dict) else {prefix + k: v})
    return out


def test_study_can_be_repeated():
    """The operator may correct old hours a little; the published numbers must still hold."""
    now = flat(rounded(numbers(load_backtest(), read("load"), read("schedule"), read("cost"), read("measured"))))
    for k, v in flat(N).items():
        assert now[k] == (v if isinstance(v, str) else pytest.approx(v, rel=0.02, abs=0.05)), k


def test_dashboard_file_is_current():
    assert json.loads((ROOT / "dashboard/data.json").read_text(encoding="utf-8")) == json.loads(json.dumps(build()))


def test_last_forecast_is_complete_and_reasonable():
    f = read("issued")
    f = f[f.issued == f.issued.max()]
    load = read("load")
    assert len(f) == 7 * 24 * 4 and (f.low <= f.forecast * 1.02).all() and (f.low < f.high).all()
    for a in AREAS:
        recent = load[(load.area == a) & (load.time >= load.time.max() - pd.Timedelta(days=60))].load
        g = f[f.area == a].sort_values("time").forecast
        assert g.between(0.6 * recent.min(), 1.4 * recent.max()).all()
        assert g.pct_change().abs().max() < 0.2  # no jumps from one hour to the next


@pytest.mark.parametrize("text", [
    f"{N['day'][CHOSEN]:.1f}%", f"{N['day']['week_ago']:.1f}%", f"{N['week'][CHOSEN]:.1f}%", f"{N['day_gain']['gain']:.1f} points", f"{N['day_gain']['low']:.1f} to {N['day_gain']['high']:.1f}",
    f"({N['operator']['schedule']:.1f}%)", f"({N['operator']['ours_older']:.1f}%)", f"({N['holidays'][CHOSEN]:.1f}% and {N['holidays']['schedule']:.1f}%)",
    f"{N['heat']['SE']['percent_per_degree']:.1f}%", f"{N['heat']['SE']['mw_per_degree']:.0f} MW", f"{HOT['no_heat_hot'] - HOT['boosted_hot']:.1f} points",
    f"by {HOT['no_heat_mild'] - HOT['boosted_mild']:.1f}",
    f"{1 - COST[CHOSEN] / COST['week_ago']:.0%}", f"R$ {COST[CHOSEN] / 100:.0f} million", f"R$ {COST['week_ago'] / 100:.0f} million", f"{N['worst_hour']}:00", f"{N['worst_hour_mape']:.1f}%",
    f"held {N['band']['1']:.0f}% on the first day and {N['band']['7']:.0f}%",
])
def test_readme_numbers_come_from_the_results(text):
    assert text in README
