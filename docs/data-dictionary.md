# Data dictionary

One Parquet file per month in each folder of `data/`. Times are Brasília time; hour 0 goes from 00:00 to 01:00.

| Folder | Columns | Source |
|---|---|---|
| `load` | `area`, `time`, `load` (average MW, with rooftop solar) | ONS, `cargaverificada`, `val_cargaglobal` |
| `schedule` | `area`, `time`, `schedule` (average MW planned by the operator) | ONS, `cargaprogramada` |
| `cost` | `area`, `time`, `cost` (R$/MWh, marginal cost) | ONS, `cmo_tm` |
| `forecast` | `city`, `time`, `d1` to `d7` (°C forecast one to seven days before) | Open-Meteo, previous runs |
| `measured` | `city`, `time`, `temperature` (°C at the weather station) | INMET, one station for each city |
| `issued` | `area`, `issued` (last day of load used), `time`, `lead`, `forecast`, `low`, `high` | This project |

Areas: SE (Southeast and Centre-West), S, NE and N, the four subsystems of the national grid.

`data/backtest.parquet`: every forecast of the rolling test. `week_ago` and `four_weeks` are the simple rules, `linear` and `boosted` the models, `mix` their average (the one used) and `no_heat` LightGBM without temperature (days 1 and 7).
