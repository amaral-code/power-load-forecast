# Power load forecast for Brazil: how much energy to buy for tomorrow

**How much energy should a trader or a distributor buy for each hour of tomorrow and of the next seven days?** The metric that moves is the forecast error, because the difference is settled at the spot price.

[**Open the dashboard**](https://amaral-code.github.io/power-load-forecast/), with a new forecast every day · [Decisions and limits](docs/decisions.md) · [Resumo em português](#resumo-em-português)

[![Daily update](https://github.com/amaral-code/power-load-forecast/actions/workflows/daily.yml/badge.svg)](https://github.com/amaral-code/power-load-forecast/actions/workflows/daily.yml) [![CI](https://github.com/amaral-code/power-load-forecast/actions/workflows/ci.yml/badge.svg)](https://github.com/amaral-code/power-load-forecast/actions/workflows/ci.yml)

![Dashboard: load of the last three days and forecast for the next seven](docs/images/dashboard.png)

## Executive summary

Rolling test from December 2025 to November 2026: 12 months, four regions, hour by hour, always with models that had not seen the month.

1. **The model misses by 2.2% for the next day; repeating last week misses by 4.7%.** On the seventh day it misses by 3.4%. The gain for the next day is 2.6 points (95% interval: 2.3 to 2.9).
2. **It also beats the schedule of the national operator (3.2%), even with one day less of data (2.7%).** The schedule is made to run the system safely, so a small error is not its only goal. On holidays the two are equal (4.1% and 4.0%).
3. **Heat is what moves the peak.** In the Southeast/Centre-West each degree above 25 °C adds 1.8% to the daily peak, about 945 MW. On days of 32 °C or more, using the temperature forecast cuts the error by 0.8 points; on the other days, by 0.3.

**Recommendation:** buy with the model, and use the top of its band when the forecast is above 32 °C. Valued at the hourly cost of energy, the volume left to the spot market falls 59%. For a company with 1% of the country's load, that is R$ 29 million a year exposed instead of R$ 71 million. On holidays, check the number by hand.

## How it works

```
ONS (load, schedule, cost) + Open-Meteo (forecasts as issued) + INMET (measured) → checks → one Parquet per month
      → features known at midnight → linear + LightGBM → forecast, band, dashboard
                       ↑ GitHub Actions, every day at 08:00 (Brasília)
```

- **No information from the future.** The model learns with the temperature forecast issued on the day, not with the temperature that happened. A test changes everything after the origin and checks that no input moves.
- **Simple rules first.** Same hour last week and the average of four weeks. Then one regression for each region and hour, and LightGBM. The average of the last two was chosen with data from June to November 2025, before the test.
- **A public record.** Each forecast stays in `data/issued` and the dashboard shows how the published ones did.
- **Experiments in MLflow.** `python -m analysis.backtest` logs every model and horizon; the same table is in `results/experiments.csv`.

| Folder | What is there |
|---|---|
| `extract/` | Sources, checks and update |
| `analysis/` | Features, models, rolling test, live forecast and study |
| `dashboard/` | Static page published on GitHub Pages |
| `data/` | Parquet by month, stored test and issued forecasts |
| `results/` | Every number quoted here |

## Run it

Python 3.13, no login. About three minutes.

```
pip install -r requirements.txt
python run.py          # update, forecast, study, dashboard
python run.py --all    # also trains the 12-month test again, about 20 minutes
pytest
```

## Where it fails

- **The South on days near holidays.** The largest error was on Good Friday 2026 (16% too high), and most of the 25 worst days are in the South, in the last week of December or next to a holiday. See `results/worst_days.csv`.
- **Around 13:00** the error is 3.1%, twice the error of the night. Rooftop solar is estimated by the operator and changes with the clouds, which the model does not see.
- **The band is a little narrow.** Made for 80% of the hours, it held 78% on the first day and 75% on the seventh.
- The exposure in reais uses the marginal cost published by the operator, inside the legal limits of the spot price of 2026. It is energy exposed to the market, not a loss.
- The model starts from the load of the whole previous day. Who buys before midnight should look at the error with one day less of data: 2.7%.

## Data

[ONS open data](https://dados.ons.org.br/) (verified load, scheduled load and marginal cost), [Open-Meteo previous runs](https://open-meteo.com/en/docs/previous-runs-api) (CC BY 4.0) and [INMET](https://portal.inmet.gov.br/dadoshistoricos). Load since May 2023, when the operator began to count rooftop solar. First extraction on 2026-12-22. Columns: [data dictionary](docs/data-dictionary.md).

## Resumo em português

**Pergunta:** quanta energia uma comercializadora ou distribuidora deve comprar para cada hora de amanhã e dos próximos sete dias?

- O modelo erra 2,2% para o dia seguinte; repetir a semana anterior erra 4,7%. No sétimo dia, erra 3,4%.
- Ele também erra menos que a programação do ONS (3,2%), mesmo usando um dia a menos de dados (2,7%). Em feriados os dois empatam.
- No Sudeste/Centro-Oeste, cada grau acima de 25 °C soma 1,8% ao pico do dia, cerca de 945 MW.

**Recomendação:** comprar pelo modelo e usar o topo da faixa quando a previsão passar de 32 °C. O volume que sobra para o mercado de curto prazo cai 59%. Para uma empresa com 1% da carga do país, são R$ 29 milhões por ano expostos, em vez de R$ 71 milhões.

A previsão é refeita todo dia por uma rotina no GitHub, e o painel mostra o acerto das previsões já publicadas.
