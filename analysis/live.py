"""Forecast for the seven days after the last complete day of load.

Each forecast is kept in data/issued, so it can be compared later with what happened.
"""

import pandas as pd

from analysis import features, models
from analysis.evaluate import BLOCK
from analysis.models import CHOSEN, LEADS
from extract.sources import DATA, SourceError, read, save

ISSUED = "issued"


def bands(b: pd.DataFrame, share: float = 0.8) -> pd.DataFrame:
    """Errors of the last 90 days of the rolling test."""
    d = b[b.day > b.day.max() - pd.Timedelta(days=90)]
    tail = (1 - share) / 2
    q = (d.load / d[CHOSEN]).groupby([d.area, d.lead, d.time.dt.hour.map(BLOCK).rename("block")]).quantile([tail, 1 - tail])
    return q.unstack().set_axis(["q_low", "q_high"], axis=1).reset_index()


def forecast() -> pd.DataFrame:
    load = read("load")
    origin = load.time.max().normalize()
    d = models.prepare(features.build(load, read("forecast"), LEADS, future=True))
    out = []
    for lead, g in d.groupby("lead"):
        train, day = g[g.target.notna()], g[g.day == origin + pd.Timedelta(days=lead)]
        if day.temp.isna().any() or day.empty:
            raise SourceError(f"no temperature forecast for day {lead}")
        out.append(day[["area", "time", "hour", "lead"]].assign(issued=origin, forecast=(models.linear(train, day) + models.boosted(train, day)) / 2))
    f = pd.concat(out, ignore_index=True)
    f["block"] = f.hour.map(BLOCK)
    f = f.merge(bands(pd.read_parquet(DATA / "backtest.parquet")), on=["area", "lead", "block"])
    return f.assign(low=f.forecast * f.q_low, high=f.forecast * f.q_high)[["area", "issued", "time", "lead", "forecast", "low", "high"]]


def main() -> None:
    f = forecast()
    print(f"forecast issued at the end of {f.issued.max():%Y-%m-%d}: {save(ISSUED, f, ['area', 'issued', 'time'])} hours new or changed")


if __name__ == "__main__":
    main()
