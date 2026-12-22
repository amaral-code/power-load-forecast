"""Hours, layout and storage."""

import pandas as pd
import pytest

from extract import sources as src


def half_hours(day: str = "2026-12-01", value: float = 100.0) -> list[dict]:
    """The source labels each half hour by its end, in UTC: 03:30Z is 00:00 to 00:30 in Brasília."""
    ends = pd.date_range(f"{day} 03:30", periods=48, freq="30min", tz="UTC")
    return [{"din_referenciautc": f"{t:%Y-%m-%dT%H:%M:%S.000Z}", "val": value + i} for i, t in enumerate(ends)]


def test_half_hours_become_brasilia_hours():
    df = src.read_half_hours(half_hours(), "SE", "val", "load")
    assert df.time.min() == pd.Timestamp("2026-12-01 00:00") and df.time.max() == pd.Timestamp("2026-12-01 23:00") and len(df) == 24
    assert df.load[0] == 100.5  # average of the first two halves


def test_hour_with_one_half_is_left_out():
    assert len(src.read_half_hours(half_hours()[:-1], "SE", "val", "load")) == 23


def test_missing_column_stops():
    with pytest.raises(src.SourceError):
        src.read_half_hours(half_hours(), "SE", "other", "load")


def hourly(days: int = 30, areas=tuple(src.AREAS)) -> pd.DataFrame:
    t = pd.date_range("2026-01-01", periods=24 * days, freq="h")
    return pd.concat([pd.DataFrame({"area": a, "time": t, "load": 100.0}) for a in areas], ignore_index=True)


def test_current_day_is_not_used_until_it_ends():
    df = hourly(3)
    df.loc[df.time >= "2026-01-03 07:00", "load"] = 0
    assert src.complete_days(df).time.max() == pd.Timestamp("2026-01-02 23:00")


def test_blackout_passes_and_broken_source_does_not():
    df = hourly(60)
    df.loc[(df.area == "N") & (df.time == "2026-01-10 09:00"), "load"] = 5
    src.check_load(df)
    df.loc[(df.area == "N") & (df.time < "2026-01-10"), "load"] = 5
    with pytest.raises(src.SourceError):
        src.check_load(df)
    with pytest.raises(src.SourceError):
        src.check_load(hourly(5).drop(index=30))
    with pytest.raises(src.SourceError):
        src.check_load(hourly(5, ("SE", "S")))


def test_saving_twice_changes_nothing_and_a_revision_changes_one_month(tmp_path):
    df = hourly(40)
    assert src.save("load", df, ["area", "time"], tmp_path) == len(df)
    before = {f.name: f.stat().st_mtime_ns for f in (tmp_path / "load").glob("*")}
    assert src.save("load", df, ["area", "time"], tmp_path) == 0
    df.loc[df.time == "2026-02-02 10:00", "load"] = 101
    assert src.save("load", df, ["area", "time"], tmp_path) == 4
    after = {f.name: f.stat().st_mtime_ns for f in (tmp_path / "load").glob("*")}
    assert before["2026-01.parquet"] == after["2026-01.parquet"] and before["2026-02.parquet"] != after["2026-02.parquet"]
    assert len(src.read("load", tmp_path)) == len(df)
