"""One row per area, origin and hour ahead. Everything in a row was known at the origin (midnight).

lead 1 = the next day (hours 1 to 24), lead 7 = the seventh day. The temperature of day k is the forecast issued k days before that hour.
"""

import holidays
import numpy as np
import pandas as pd

from extract.sources import CITIES

AREAS = ["SE", "S", "NE", "N"]
NAMES = {"SE": "Southeast/Centre-West", "S": "South", "NE": "Northeast", "N": "North"}
CARNIVAL = -47  # days from Easter; not a legal holiday, but the load falls


def wide_load(load: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Day by hour for each area."""
    d = load.assign(day=load.time.dt.normalize(), hour=load.time.dt.hour)
    return {a: g.pivot(index="day", columns="hour", values="load") for a, g in d.groupby("area")}


def days_off(first: pd.Timestamp, last: pd.Timestamp) -> pd.DataFrame:
    """National holidays, Carnival and Corpus Christi, and the days next to them."""
    years = range(first.year, last.year + 2)
    off = {pd.Timestamp(d) for d in holidays.country_holidays("BR", years=years)}
    good_friday = [pd.Timestamp(d) for d, n in holidays.country_holidays("BR", years=years).items() if "Sexta" in n or "Friday" in n]
    for g in good_friday:
        easter = g + pd.Timedelta(days=2)
        off |= {easter + pd.Timedelta(days=k) for k in (CARNIVAL - 1, CARNIVAL, 60)}
    off |= {pd.Timestamp(y, 12, d) for y in years for d in (24, 31)}
    days = pd.date_range(first, last)
    h = days.isin(sorted(off))
    before, after = (days + pd.Timedelta(days=1)).isin(sorted(off)), (days - pd.Timedelta(days=1)).isin(sorted(off))
    year_end = ((days.month == 12) & (days.day >= 22)) | ((days.month == 1) & (days.day <= 3))
    return pd.DataFrame({"holiday": h, "bridge": ~h & (before | after), "year_end": year_end}, index=days).astype(int)


def area_temperature(forecast: pd.DataFrame, lead: int, area: str) -> pd.Series:
    """Average of the cities of the area, weighted by population."""
    f = forecast[forecast.city.map(lambda c: CITIES[c][0]) == area]
    w = f.city.map(lambda c: CITIES[c][4])
    v = f[f"d{lead}"]
    return (v * w).groupby(f.time).sum() / w.where(v.notna()).groupby(f.time).sum()


def build(load: pd.DataFrame, forecast: pd.DataFrame, leads: list[int], future: bool = False) -> pd.DataFrame:
    """`future` keeps the days that have not happened yet, for the live forecast."""
    out = []
    for area, L in wide_load(load).items():
        days = L.index.union(pd.date_range(L.index[-1], periods=8)) if future else L.index
        off = days_off(days[0], days[-1])
        normal = L.where(L.index.to_series().map(off.holiday).eq(0), axis=0)  # a holiday is a bad reference for a common day
        for lead in leads:
            origin = days - pd.Timedelta(days=lead)  # last day with known load
            t = area_temperature(forecast, lead, area)
            T = t.to_frame("t").assign(day=t.index.normalize(), hour=t.index.hour).pivot(index="day", columns="hour", values="t").reindex(days)
            weekday = days.day_of_week
            back = 7 * int(np.ceil(lead / 7))
            same = {k: normal.reindex(days - pd.Timedelta(days=back + 7 * k)) for k in range(4)}
            stack = np.stack([s.to_numpy(dtype=float) for s in same.values()])
            seen = np.isfinite(stack).sum(axis=0)
            typical = pd.DataFrame(np.nansum(stack, axis=0) / np.where(seen, seen, np.nan), index=days, columns=L.columns)
            level = L.mean(axis=1)
            t_day = T.mean(axis=1)
            for h in range(24):
                out.append(pd.DataFrame({
                    "area": area, "day": days, "hour": h, "lead": lead, "load": L[h].reindex(days).to_numpy(),
                    "week_ago": L[h].reindex(days - pd.Timedelta(days=back)).to_numpy(), "typical": typical[h].to_numpy(),
                    "last_day": L[h].reindex(origin).to_numpy(), "last_level": level.reindex(origin).to_numpy(),
                    "week_level": level.rolling(7).mean().reindex(origin).to_numpy(), "month_level": level.rolling(28).mean().reindex(origin).to_numpy(),
                    "weekday": weekday, "weekend": (weekday >= 5).astype(int), "season": np.cos(2 * np.pi * (days.day_of_year - 15) / 365.25),
                    "holiday": off.holiday.to_numpy(), "bridge": off.bridge.to_numpy(), "year_end": off.year_end.to_numpy(),
                    "temp": T[h].to_numpy(), "temp_day": t_day.to_numpy(), "temp_max": T.max(axis=1).to_numpy(), "temp_3h": T[[max(0, h - k) for k in range(3)]].mean(axis=1).to_numpy(),
                    "temp_before": t_day.shift(1).to_numpy(),
                }))
    d = pd.concat(out, ignore_index=True)
    d["time"] = d.day + pd.to_timedelta(d.hour, unit="h")
    return d
