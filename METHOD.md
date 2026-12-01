# Forecasting logic – specification for the Demand Planning Suite

`forecast_logic.py` is the single reference implementation. It starts from the raw file
(`weekly_sales_price_data_shared.xls`) and with `overrides.json` reproduces the submitted `Demand_Forecast_13w.csv` exactly
(0 units difference on all 10 series). The suite should port this logic, then check its output against the files here.

```
python3 forecast_logic.py weekly_sales_price_data_shared.xls outputs/ overrides.json   # submitted forecast
python3 forecast_logic.py weekly_sales_price_data_shared.xls outputs/                  # generic default only
```

Run time is about 80 seconds (ARIMAX order search dominates). Requires numpy, pandas and statsmodels.

## 1. Data rules (generic; nothing refers to a product, region or date)

| Rule | Definition |
|---|---|
| Series start | First week that opens 4 consecutive weeks with units > 0 and a recorded price. Earlier weeks are excluded from modelling. |
| Missing price | Carried forward from the last recorded week (no future information). |
| Price regime | A new regime starts at week t when the price at t **and** the Q75 of weeks t..t+7 both differ from the Q75 of the previous 8 weeks by more than 50%, in the same direction. Q75 is used so promotions do not trigger it. |
| Lifecycle product | A product with at least one regime change. It gets no seasonal index and is fitted on its current regime only (if that regime has 12+ weeks). |
| End-of-series flag | If the last week's price differs from the Q75 of the previous 8 weeks by more than 50%, flag a possible regime change that cannot be confirmed yet. |
| Too little history | A series with fewer than 26 usable weeks, or without data up to the last week, gets no forecast: its CSV column stays empty and the code prints a warning. |
| Relative price | Price ÷ Q75 of up to 13 prior weeks in the same regime (needs 3+ weeks, else 1.0). |

On this data the rules find exactly one regime change: Product 5, both regions, 13 Dec 2021. The end-of-series flag fires for Product 5 on 4 Apr 2022.

## 2. Seasonal index

Multiplicative, monthly, per product, following the Module 6 TES steps:

1. For each region, fit a linear trend `a + b·t` to weekly units.
2. Ratio = actual ÷ trend for every week.
3. Average the ratios by calendar month, **pooling both regions**.
4. Normalise so the 12 months average 1.0. Peak weeks are kept.

Guards: lifecycle products, and any product whose trend line falls below 10% of its mean, get 1.0 for every month.

This is why a simple monthly average of units does not reproduce the index (differences up to ~0.5 for P2): the trend is removed first, regions are pooled, and the result is normalised. `Seasonal_Index.csv` holds the final values (fitted on all 92 weeks). In the backtest, the index is **recomputed from the training weeks only** at every origin, so there is no leakage.

## 3. Future price assumption

Each series uses the geometric mean of its relative price over its last 26 weeks. This includes promotions at their recent depth and frequency (about 16% below regular for P1 and P3, 4–7% for P2 and P4). **This replaces the median non-promotion price in the handover file; report and suite should both use this rule** The web app shows this assumption under "Why this method, and which future price is assumed"; the planner does not change it there.

## 4. Methods

`y` = weekly units, `c` = seasonal index of the week's month, `h` = 1..13.

| Method | Formula / parameters |
|---|---|
| Naive | Last observed week, flat. |
| Moving average (13w) | Mean of the last 13 weeks, flat. |
| SES | Level `l ← α·y + (1−α)·l`, start = mean of first 4 weeks. α from grid 0.05–0.95 (step 0.05) minimising in-sample one-step SSE. Flat. |
| Holt (trend) | Level + trend, α and β from grid 0.05–0.95 (step 0.1) by SSE. Trend starts at (mean of weeks 5–8 − mean of weeks 1–4) ÷ 4. Forecast `l + h·b`. |
| Holt-Winters (seasonal) | Holt on deseasonalised units `y/c`, multiplied back by `c` of the forecast month. (Seasonality is a fixed monthly index, not updated within the year: there are fewer than two full years.) |
| Regression (price) | OLS: `ln y = β0 + β1·ln(relative price) + β2·ln c + β3·t`. Forecast with the future price assumption. |
| ARIMAX (price) | ARIMA(p,d,q) on `ln(y/c)` with exogenous `ln(relative price)`; p,q ∈ {0,1,2}, d ∈ {0,1}, constant if d = 0; order by lowest AIC. Forecast × `c`. |
| Combination | Simple average of SES, Holt-Winters, Regression and ARIMAX. |
| Robust seasonal level | Last 13 deseasonalised weeks; weighted median with weights 1/y (the level that minimises MAPE), × `c`. |
| Phase-weighted level | Current regime only. Weeks tagged ramp-up (first 3 of the regime), peak (> 1.5 × median), trough (< 0.5 × median), steady (rest). Weighted mean with weights ramp-up 0, peak 0, steady 0.25, trough 2, times 0.7^(weeks ago). Weights are judgement values from an earlier exploratory test on few weeks; the backtest in section 5 does not validate them (section 8). |

Fitted parameters (ARIMAX order, price elasticity, future relative price) are in `Model_Parameters.csv`.

## 5. Backtest

- 9 rolling origins, each forecasting 13 weeks, placed 53, 40, 36, 32, 28, 24, 20, 16 and 13 weeks before the end of the history (an origin needs 26 earlier weeks, so shorter files have fewer; below 39 weeks the code stops with a message). On this data: 5 Apr 2021, 5 Jul, 2 Aug, 30 Aug, 27 Sep, 25 Oct, 22 Nov, 20 Dec 2021, and 10 Jan 2022 (the official split: train to 3 Jan 2022).
- At each origin **everything is rebuilt from data before the origin**: series start, regimes, relative price, seasonal index, fits.
- MAPE = mean of |forecast − actual| ÷ actual over the 13 weeks (weeks with zero actuals are skipped; there are none in these test windows). Bias = (Σ forecast − Σ actual) ÷ Σ actual; positive means too high.
- `Backtest_Detail.csv`: every method × series × origin (900 rows), all 10 methods for all 10 series, including Product 5. `lifecycle_at_origin` shows whether a regime change was already detectable at that origin.
- `Backtest_Summary.csv`: per method × series, average over all origins, official split and same-season origin (5 Apr 2021).

MAPE of the submitted method set (mean over series):

| Series | Official split | All 9 origins | Same season |
|---|---|---|---|
| Products 1–4 (8 series) | 39.7% | 48.3% | 56.5% |
| All 10 series | 50.5% | 52.5% | 57.0% |

Method choice used these same origins, so the figures are likely optimistic.

## 6. Method selection

**Generic default (`select_methods`)**: per product, regions pooled, the method with the lowest mean MAPE over all origins. Lifecycle products use the phase-weighted level. On this data the rule picks:

| Product | Generic rule | Submitted CSV | Reason for any difference |
|---|---|---|---|
| P1 | Robust seasonal level | Robust seasonal level | – |
| P2 | Regression (price) | Combination | Regression relies on a positive price elasticity (+0.95 to +1.26), which is a seasonal artefact, not real price response. Combination dilutes it. |
| P3 | Regression (price) | Regression (price) | – |
| P4 | Moving average (13w) | Robust seasonal level | The real forecast starts right after the spring peak. In the same-season test (5 Apr 2021) the moving average scored 162% MAPE (+43% bias) because it carries the peak forward. |
| P5 | Phase-weighted level | Phase-weighted level | – |

The web app uses these methods as fixed settings; the planner does not switch them. Under "Why this method" it shows the automatic pick, the team's reason (`method_reasons.json`) and the error figures of both. The two judgement overrides should also be visible in the written report. The code holds no product-specific choices: the two overrides live in `overrides.json`, an optional input. Without it the code uses the generic default, which gives a different CSV for P2 and P4.

Note: the phase-weighted level is not offered for non-lifecycle products by default. If allowed, it would score lowest for P1, P2 and P4 too (43.6% vs 48% on average), but with about −46% bias.

## 7. 52-week view and planning forecast

- `Forecast_52w.csv` extends the submitted method to 52 weeks; weeks 14–52 are labelled *indicative only* (92 weeks of history, under two seasonal cycles).
- `forecast_mape` is the MAPE-optimised number (submitted). Several chosen methods lean low in the backtest.
- `forecast_planning` = forecast ÷ (1 + average backtest bias of that method and product), **weeks 1–13 only**, because the bias was measured on 13-week horizons. Lifecycle products get no correction. On this data the 13-week totals are 125,451 (planning) and 87,604 (submitted); the last 13 weeks of actuals total 122,220. A close total does not show that each series is accurate.
- `level_warning` flags a series whose 52-week forecast total differs by more than 30% from its last 52 weeks of actuals (the threshold is a judgement value). This applies to `forecast_mape` too. Trend terms are extrapolated over the whole year; in the regression the trend is exponential.

## 8. Known limitations

- **Product 5 is not validated by the backtest.** A regime change needs 8 weeks of prices to be detected; the new regime starts 13 Dec 2021 and the last origin is 10 Jan 2022. No origin recognises Product 5 as a lifecycle product, so the phase-weighted level was never fitted on the new regime. Its backtest figures (about 69% over all origins, 93–94% on the official split, bias about −97% there) therefore do not measure the accuracy of the submitted 70 / 87 units per week. That forecast is a judgement with high uncertainty, and so are the phase weights. The ~80% and 315–400% figures in the earlier forecast workbook come from other tests (a scenario expectation and a within-regime test) that this code does not reproduce.
- The official-split MAPE of about 40% covers Products 1–4 only; over all 10 series it is 50.5% (table in section 5).
- P4: on the official split alone, naive (23%) beats the submitted method (53%). The choice rests on the other origins, especially the same-season test.
- Week labels: not confirmed whether dates mark the start or end of the week; this decides whether the week labelled 29 Nov 2021 contains Black Friday.
