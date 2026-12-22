# Decisions and limits

## Data

- **Verified load, not the hourly load curve.** The operator publishes two series of load. They differ by 1.5% to 3.7% on average, and by about 6% in the early afternoon in the Southeast. The schedule follows the definition of the verified load, so only that one allows a fair comparison.
- **Starts in May 2023.** On 29 April 2023 the operator began to add rooftop solar to the load. Older data is another variable.
- **Forecast temperature as it was issued.** Testing with the measured temperature would give the model something nobody knows the day before. Open-Meteo keeps the forecasts issued one to seven days earlier. The model of day 3 learns only with three-day-old forecasts.
- **Fifteen cities**, weighted by the population of their states (2022 census). They do not cover the interior, which is hotter in São Paulo.
- **Blackout of 15 August 2023** stays in the data. The check of range accepts a few very low hours, not many.

## Models

- **Loads as a ratio to the average of the last 28 days.** Trees cannot predict above what they have seen, and the load grows.
- **References without holidays.** The average of the last four weeks ignores holidays; otherwise the week after a holiday would be wrong.
- **One model for each day ahead**, trained again on the first day of each month with only what was known at the first origin of the month.
- **Choice before the test.** From June to November 2025 the errors for the next day were 2.06% (linear), 1.92% (LightGBM) and 1.87% (average).
- **The linear model does not extrapolate.** The first live forecast had a jump at 7 a.m. of 27 December: heat at that hour is rare and its effect had been estimated with few days. Now heat variables with less than 60 cases are left out and inputs stay inside the range seen in training. The error in the test did not change; the jump disappeared.
- **Band.** Quantiles of the errors of the 90 days before each month, by region, day ahead and part of the day.

## Comparison with the operator

- The schedule for a day is made during the day before. Our forecast for the next day uses the whole day before, so the fair comparison is the forecast one day older: 2.7% against 3.2%.
- The schedule was 1.7% below the load on average in the period. Part of the difference is this constant deviation, which may be a choice.

## Heat and peak

- Regression of the logarithm of the daily peak on growth, weekday, holidays, and degrees above and below 25 °C in the day and in the day before. Measured temperature from INMET, errors robust to correlation between close days (Newey–West, 14 lags).
- In the Northeast only 535 days have enough stations working, so that number is less certain.
- On the 20 highest peaks, heat explains 13% of the load in the Southeast/Centre-West.

## Interval of the gain

Whole weeks are drawn again 2,000 times. Errors of close hours are alike, and treating them as independent would give a false precision.
