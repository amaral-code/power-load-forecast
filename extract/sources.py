"""Hourly power load, the operator's own schedule, temperature forecasts as they were issued, measured temperature and energy cost.

python -m extract.sources            what changed since the last run (used by the scheduled job)
python -m extract.sources --history  everything since May 2023, plus the measured temperature (four files of 100 MB)

All times are Brasília time. Hour 0 is the hour from 00:00 to 01:00.
"""

import io
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

ROOT = Path(__file__).resolve().parents[1]
DATA, RAW = ROOT / "data", ROOT / "data" / "raw"
START = date(2023, 5, 1)  # since 29 April 2023 the operator counts rooftop solar in the load
BUCKET = "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/"
COST = BUCKET + "cmo_tm/CMO_SEMIHORARIO_{year}.parquet"
LOAD = "https://apicarga.ons.org.br/prd/cargaverificada"  # same definition as the schedule, so the two can be compared
SCHEDULE = "https://apicarga.ons.org.br/prd/cargaprogramada"
FORECAST = "https://previous-runs-api.open-meteo.com/v1/forecast"
MEASURED = "https://portal.inmet.gov.br/uploads/dadoshistoricos/{year}.zip"
AREAS = {"SE": "SECO", "S": "S", "NE": "NE", "N": "N"}
LEADS = range(1, 8)
# area, latitude, longitude, weather station, population of the state in the 2022 census (millions), used as weight
CITIES = {
    "São Paulo": ("SE", -23.55, -46.63, "A701", 44.4), "Belo Horizonte": ("SE", -19.92, -43.94, "A521", 20.5), "Rio de Janeiro": ("SE", -22.91, -43.20, "A621", 16.1),
    "Goiânia": ("SE", -16.68, -49.25, "A002", 7.1), "Cuiabá": ("SE", -15.60, -56.10, "A901", 3.7), "Brasília": ("SE", -15.79, -47.88, "A001", 2.8),
    "Curitiba": ("S", -25.43, -49.27, "A807", 11.4), "Porto Alegre": ("S", -30.03, -51.23, "A801", 10.9), "Florianópolis": ("S", -27.60, -48.55, "A806", 7.6),
    "Salvador": ("NE", -12.97, -38.51, "A401", 14.1), "Recife": ("NE", -8.05, -34.88, "A301", 9.1), "Fortaleza": ("NE", -3.72, -38.54, "A305", 8.8),
    "Belém": ("N", -1.46, -48.49, "A201", 8.1), "São Luís": ("N", -2.53, -44.30, "A203", 6.8), "Manaus": ("N", -3.12, -60.02, "A101", 3.9),
}


class SourceError(Exception):
    """The source is not what the pipeline expects."""


def session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0"
    s.mount("https://", HTTPAdapter(max_retries=Retry(5, backoff_factor=3, status_forcelist=[429, 500, 502, 503, 504]), pool_maxsize=8))
    return s


def need(df: pd.DataFrame, columns: set, name: str) -> None:
    if missing := columns - set(df.columns):
        raise SourceError(f"{name}: columns missing: {sorted(missing)}")


def read_half_hours(rows: list[dict], area: str, column: str, name: str) -> pd.DataFrame:
    """Half hours, labelled by their end in UTC, averaged to hours. An hour with only one half is left out."""
    df = pd.DataFrame(rows)
    need(df, {"din_referenciautc", column}, name)
    end = pd.to_datetime(df.din_referenciautc, utc=True).dt.tz_localize(None) - pd.Timedelta(hours=3)
    df = pd.DataFrame({"time": (end - pd.Timedelta(minutes=30)).dt.floor("h"), name: pd.to_numeric(df[column], errors="coerce")}).dropna()
    hours = df.groupby("time")[name].agg(["mean", "size"]).query("size == 2")["mean"]
    return hours.rename(name).reset_index().assign(area=area)[["area", "time", name]]


def read_cost(content: bytes) -> pd.DataFrame:
    df = pd.read_parquet(io.BytesIO(content))
    need(df, {"id_subsistema", "din_instante", "val_cmo"}, "energy cost")
    out = pd.DataFrame({"area": df.id_subsistema.str.strip(), "time": pd.to_datetime(df.din_instante).dt.floor("h"), "cost": pd.to_numeric(df.val_cmo, errors="coerce")})
    return out[out.area.isin(AREAS)].dropna().groupby(["area", "time"], as_index=False).cost.mean()


def read_forecast(answer: dict, city: str) -> pd.DataFrame:
    """Column d3 is the forecast for that hour issued three days before."""
    h = answer["hourly"]
    return pd.DataFrame({"city": city, "time": pd.to_datetime(h["time"]), **{f"d{k}": pd.Series(h[f"temperature_2m_previous_day{k}"], dtype="float32") for k in LEADS}}).dropna(subset=["d7"])


def read_measured(archive: Path) -> pd.DataFrame:
    station = {v[3]: k for k, v in CITIES.items()}
    out = []
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            parts = name.rsplit("/", 1)[-1].split("_")
            if len(parts) > 3 and parts[3] in station:
                df = pd.read_csv(io.BytesIO(z.read(name)), sep=";", skiprows=8, encoding="latin1", dtype=str)
                temp = next((c for c in df.columns if c.startswith("TEMPERATURA DO AR - BULBO SECO")), None)
                if temp is None:
                    raise SourceError(f"measured temperature: no temperature column in {name}")
                t = pd.to_datetime(df.iloc[:, 0].str.replace("/", "-") + " " + df.iloc[:, 1].str[:2] + ":00", format="%Y-%m-%d %H:%M") - pd.Timedelta(hours=3)
                out.append(pd.DataFrame({"city": station[parts[3]], "time": t, "temperature": pd.to_numeric(df[temp].str.replace(",", "."), errors="coerce")}))
    return pd.concat(out, ignore_index=True).query("temperature > -20").dropna()


def fetch_half_hours(s: requests.Session, url: str, column: str, name: str, start: date, end: date) -> pd.DataFrame:
    jobs = [(a, d) for a in AREAS for d in pd.date_range(start, end, freq="80D")]

    def one(job: tuple) -> pd.DataFrame:
        area, first = job
        last = min(first + pd.Timedelta(days=79), pd.Timestamp(end))
        r = s.get(url, params={"dat_inicio": f"{first:%Y-%m-%d}", "dat_fim": f"{last:%Y-%m-%d}", "cod_areacarga": AREAS[area]}, timeout=180)
        r.raise_for_status()
        rows = r.json()
        if not rows:
            raise SourceError(f"{name}: nothing for {area} from {first:%Y-%m-%d}")
        return read_half_hours(rows, area, column, name)
    with ThreadPoolExecutor(4) as pool:
        return pd.concat(pool.map(one, jobs), ignore_index=True)


def fetch_forecast(s: requests.Session, start: date, end: date) -> pd.DataFrame:
    """The free service is slow with old dates, so finished quarters are kept in data/raw and a broken download can continue."""
    jobs = [(c, d) for c in CITIES for d in pd.date_range(start, end, freq="92D")]

    def one(job: tuple) -> pd.DataFrame:
        city, first = job
        last = min(first + pd.Timedelta(days=91), pd.Timestamp(end))
        kept = RAW / "forecast" / f"{CITIES[city][3]}_{first:%Y%m%d}_{last:%Y%m%d}.parquet"
        if kept.exists():
            return pd.read_parquet(kept)
        r = s.get(FORECAST, params={"latitude": CITIES[city][1], "longitude": CITIES[city][2], "start_date": f"{first:%Y-%m-%d}", "end_date": f"{last:%Y-%m-%d}",
                                    "timezone": "America/Sao_Paulo", "hourly": ",".join(f"temperature_2m_previous_day{k}" for k in LEADS)}, timeout=180)
        r.raise_for_status()
        df = read_forecast(r.json(), city)
        if last < pd.Timestamp(date.today()):
            kept.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(kept, index=False)
        return df
    with ThreadPoolExecutor(4) as pool:
        return pd.concat(pool.map(one, jobs), ignore_index=True)


def read(name: str, data: Path = DATA) -> pd.DataFrame:
    files = sorted((data / name).glob("*.parquet"))
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def save(name: str, new: pd.DataFrame, keys: list[str], data: Path = DATA) -> int:
    """One file a month. New rows replace old ones with the same key; a month without news is not written again. Returns the rows added or changed."""
    if new.duplicated(keys).any():
        raise SourceError(f"{name}: repeated rows")
    value, changed = [c for c in new if c not in keys], 0
    new = new.assign(**{c: new[c].astype("float32").round(2) for c in value})
    for month, part in new.groupby(new.time.dt.strftime("%Y-%m")):
        path = data / name / f"{month}.parquet"
        old = pd.read_parquet(path) if path.exists() else part.iloc[:0]
        out = pd.concat([old, part], ignore_index=True).drop_duplicates(keys, keep="last").sort_values(keys, ignore_index=True)
        n = len(out.merge(old, how="left", indicator=True).query("_merge == 'left_only'"))
        if n:
            path.parent.mkdir(parents=True, exist_ok=True)
            out.to_parquet(path, index=False, compression="zstd", compression_level=19)
        changed += n
    return changed


def complete_days(df: pd.DataFrame) -> pd.DataFrame:
    """The current day comes with zeros in the hours that have not happened."""
    good = df[df.load > 0]
    return good[good.groupby(["area", good.time.dt.normalize()]).load.transform("size") == 24]


def check_load(df: pd.DataFrame) -> None:
    hours = df.groupby("area").time.agg(["min", "max", "size"])
    if set(hours.index) != set(AREAS) or ((hours["max"] - hours["min"]) / pd.Timedelta(hours=1) + 1 != hours["size"]).any():
        raise SourceError("load: an area or an hour is missing")
    middle = df.groupby("area").load.transform("median")
    low = (df.load < 0.3 * middle).groupby(df.area).mean()  # the blackout of 15 August 2023 is real: a few hours, not many
    if (df.load > 2.5 * middle).any() or (low > 0.005).any():
        raise SourceError("load: value out of range")


def update(history: bool = False) -> dict[str, int]:
    s, today = session(), date.today()
    first = START if history else today - timedelta(days=20)
    years = range(first.year, today.year + 1)

    def file(url: str) -> bytes:
        r = s.get(url, timeout=180)
        r.raise_for_status()
        return r.content
    with ThreadPoolExecutor(4) as pool:
        schedule = pool.submit(fetch_half_hours, s, SCHEDULE, "val_cargaglobalprogramada", "schedule", first, today)
        forecast = pool.submit(fetch_forecast, s, first, today + timedelta(days=7))
        load = pool.submit(fetch_half_hours, s, LOAD, "val_cargaglobal", "load", first, today)
        cost = pd.concat(pool.map(lambda y: read_cost(file(COST.format(year=y))), years))
        load, cost = complete_days(load.result()), cost[cost.time >= pd.Timestamp(START)]
        check_load(load)
        tables = {"load": (load, ["area", "time"]), "cost": (cost, ["area", "time"]), "schedule": (schedule.result(), ["area", "time"]), "forecast": (forecast.result(), ["city", "time"])}
    if history:
        RAW.mkdir(parents=True, exist_ok=True)
        for y in years:
            if not (RAW / f"inmet_{y}.zip").exists():
                (RAW / f"inmet_{y}.zip").write_bytes(file(MEASURED.format(year=y)))
        with ThreadPoolExecutor(4) as pool:
            measured = pd.concat(pool.map(lambda y: read_measured(RAW / f"inmet_{y}.zip"), years))
        tables["measured"] = (measured[measured.time >= pd.Timestamp(START)], ["city", "time"])
    return {name: save(name, df, keys) for name, (df, keys) in tables.items()}


def main() -> None:
    try:
        print(", ".join(f"{k}: {v} rows new or changed" for k, v in update("--history" in sys.argv).items()))
    except SourceError as error:
        sys.exit(f"stopped, nothing was written: {error}")
    last = read("load").time.max()
    if (pd.Timestamp.today() - last).days > 7:
        sys.exit(f"the last load is from {last}: the source stopped being updated")


if __name__ == "__main__":
    main()
