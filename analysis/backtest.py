"""Rolling test: 12 months the models had not seen, plus three months before to calibrate the first intervals.

About 10 minutes. The forecasts stay in data/backtest.parquet, so the numbers can be checked without training again.
"""

import os
from pathlib import Path

import mlflow
import pandas as pd

from analysis import evaluate as ev
from analysis import features, models
from extract.sources import DATA, ROOT, read

CALIBRATION, FIRST, LAST = models.CALIBRATION, models.FIRST, models.LAST
MODELS = {"week_ago": lambda _, d: models.same_hour_last_week(d), "four_weeks": lambda _, d: models.four_week_average(d), "linear": models.linear, "boosted": models.boosted}
WITHOUT_HEAT = {"no_heat": lambda t, d: models.boosted(t, d, heat=False)}


def forecasts(d: pd.DataFrame, first: str = CALIBRATION, last: str = LAST) -> pd.DataFrame:
    b = models.backtest(d, first, last, MODELS)
    b["mix"] = (b.linear + b.boosted) / 2
    no_heat = models.backtest(d[d.lead.isin([1, 7])], first, last, WITHOUT_HEAT)
    return b.merge(no_heat[["area", "time", "lead", "no_heat"]], on=["area", "time", "lead"], how="left")


def log_runs(b: pd.DataFrame, folder: Path) -> pd.DataFrame:
    """One MLflow run for each model and lead; the same table goes to results/experiments.csv."""
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    mlflow.set_tracking_uri((folder / "mlruns").as_uri())
    mlflow.set_experiment("load-forecast")
    rows = []
    for name in [*MODELS, "mix", "no_heat"]:
        for lead, g in b[b[name].notna()].groupby("lead"):
            metrics = {f"mape_{a}": ev.mape(p, name) for a, p in g.groupby("area")} | {"mape": ev.by_area_first(g, name)}
            with mlflow.start_run(run_name=f"{name}-lead{lead}"):
                mlflow.log_params({"model": name, "lead": lead, "test_from": FIRST, "test_to": LAST, **({"rounds": models.ROUNDS, **models.PARAMS} if name in ("boosted", "no_heat") else {})})
                mlflow.log_metrics(metrics)
            rows.append({"model": name, "lead": lead, **metrics})
    return pd.DataFrame(rows)


def main() -> None:
    d = models.prepare(features.build(read("load"), read("forecast"), models.LEADS))
    b = forecasts(d).drop(columns=["hour", "holiday"])
    b[b.select_dtypes("float").columns] = b.select_dtypes("float").astype("float32").round(1)
    b.to_parquet(DATA / "backtest.parquet", index=False, compression="zstd", compression_level=19)
    test = b[b.day >= FIRST]
    log_runs(test, ROOT).to_csv(ROOT / "results" / "experiments.csv", index=False, float_format="%.3f", lineterminator="\n")
    print(f"{len(test):,} hourly forecasts tested")


if __name__ == "__main__":
    main()
