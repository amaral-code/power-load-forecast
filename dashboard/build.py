"""Writes dashboard/data.json: the forecast for the next days and the results of the rolling test. It is the only file the page reads."""

import json

import pandas as pd

from analysis.features import AREAS, NAMES
from analysis.models import CHOSEN
from extract.sources import ROOT, read

OUT = ROOT / "dashboard" / "data.json"
GW = {"d": 1, "suf": " GW"}
PCT = {"d": 1, "suf": "%"}


def gw(s: pd.Series) -> list:
    return [None if pd.isna(v) else round(v / 1000, 2) for v in s]


def next_days(f: pd.DataFrame, load: pd.DataFrame) -> dict:
    """Three days that happened and seven of forecast."""
    out = {}
    for a in AREAS:
        g = f[f.area == a].set_index("time")
        past = load[(load.area == a) & (load.time >= g.index[0] - pd.Timedelta(days=3))].set_index("time").load
        hours = past.index.union(g.index)
        g = g.reindex(hours)
        out[NAMES[a]] = {"x": [f"{t:%b %d, %H:00}" for t in hours], "series": [{"name": "Load", "y": gw(past.reindex(hours))}, {"name": "Forecast", "y": gw(g.forecast), "lo": gw(g.low), "hi": gw(g.high)}]}
    return out


def record(issued: pd.DataFrame, load: pd.DataFrame) -> str:
    """How the forecasts already published did."""
    d = issued[issued.lead == 1].merge(load, on=["area", "time"])
    if d.empty:
        return "The first published forecast has not been checked yet."
    return f"Published one-day forecasts checked so far: {d.issued.nunique()} days, average error {100 * (d.forecast / d.load - 1).abs().groupby(d.area).mean().mean():.1f}%."


def build() -> dict:
    n = json.loads((ROOT / "results/numbers.json").read_text(encoding="utf-8"))
    lead, hour = pd.read_csv(ROOT / "results/by_lead.csv"), pd.read_csv(ROOT / "results/by_hour.csv")
    issued, load = read("issued"), read("load")
    f = issued[issued.issued == issued.issued.max()].sort_values(["area", "time"])
    first = f[f.lead == 1]
    peak = first.loc[first[first.area == "SE"].forecast.idxmax()]
    d, w, op, heat = n["day"], n["week"], n["operator"], n["heat"]
    return {
        "title": "Power load in Brazil: the next seven days",
        "question": "An energy trader or distributor decides every day how much energy to buy for tomorrow. The metric is the forecast error, which is settled at the spot price.",
        "answer": f"In 12 months of test the model misses by {d[CHOSEN]:.1f}% for the next day. Repeating last week misses by {d['week_ago']:.1f}%. "
                  f"Each degree above 25 °C adds {heat['SE']['percent_per_degree']:.1f}% to the peak in the Southeast/Centre-West.",
        "kpis": [
            {"label": "Error, next day", "value": f"{d[CHOSEN]:.1f}%", "note": f"{d['week_ago']:.1f}% with the same hour last week"},
            {"label": "Error, seventh day", "value": f"{w[CHOSEN]:.1f}%", "note": f"{w['week_ago']:.1f}% with the same hour last week"},
            {"label": f"Southeast peak on {peak.time:%b %d}", "value": f"{peak.forecast / 1000:.1f} GW", "note": f"at {peak.time:%H:00}, 80% band {peak.low / 1000:.1f} to {peak.high / 1000:.1f}"},
            {"label": "One degree more, Southeast", "value": f"+{heat['SE']['mw_per_degree']:,.0f} MW", "note": "on the daily peak, above 25 °C"},
        ],
        "filters": [{"key": "area", "label": "Region", "options": [NAMES[a] for a in AREAS], "value": NAMES["SE"]}],
        "charts": [
            {"title": "Last three days and the next seven", "subtitle": f"Hourly load. Forecast issued at the end of {f.issued.max():%Y-%m-%d}, Brasília time", "type": "line", "wide": True, "by": "area", "format": GW, "zero": False,
             "data": next_days(f, load), "note": f"Band: made for 80% of the hours; in the test it held {n['band']['1']:.0f}% on the first day and {n['band']['7']:.0f}% on the seventh. {record(issued, load)}"},
            {"title": "Error by day ahead", "subtitle": "Average error (MAPE), rolling test, average of the four regions", "type": "line", "format": PCT,
             "data": {"x": [f"day {k}" for k in lead.lead], "series": [{"name": n2, "y": lead[c].round(2).tolist()} for n2, c in (("Model", CHOSEN), ("Same hour last week", "week_ago"), ("Average of four weeks", "four_weeks"))]}},
            {"title": "Error by hour, next day", "subtitle": "Average error (MAPE), rolling test, average of the four regions", "type": "line", "format": PCT,
             "data": {"x": [f"{h}h" for h in hour.hour], "series": [{"name": n2, "y": hour[c].round(2).tolist()} for n2, c in (("Model", CHOSEN), ("Same hour last week", "week_ago"), ("Operator's schedule", "schedule"))]}},
            {"title": "Against the operator's schedule", "subtitle": "Average error (MAPE), next day", "type": "bar", "format": PCT,
             "data": {"names": ["Model with one day less of data", "Operator's schedule"], "rows": [{"label": NAMES[a].replace("Southeast/Centre-West", "Southeast"), "v": [round(op["areas"][a]["ours_older"], 2), round(op["areas"][a]["schedule"], 2)]} for a in AREAS]},
             "note": "The operator plans during the day before, so here the model also ignores that day. The schedule is made to run the system safely, not only to have a small error."},
            {"title": "What one degree does to the peak", "subtitle": "Increase of the daily peak for each degree above 25 °C, with 95% interval", "type": "bar", "format": PCT,
             "data": {"rows": [{"label": NAMES[a].replace("Southeast/Centre-West", "Southeast"), "v": [round(heat[a]["percent_per_degree"], 2)], "lo": round(heat[a]["low"], 2), "hi": round(heat[a]["high"], 2),
                                "note": f"{heat[a]['mw_per_degree']:,.0f} MW"} for a in AREAS]}},
        ],
        "source": f"ONS (load, schedule, energy cost), Open-Meteo (temperature forecasts, CC BY 4.0) and INMET (measured temperature). Rolling test from {n['from']} to {n['to']}. Updated every day by a scheduled job.",
        "repo": "https://github.com/amaral-code/power-load-forecast",
    }


def main() -> None:
    OUT.write_text(json.dumps(build(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print("dashboard/data.json written")


if __name__ == "__main__":
    main()
