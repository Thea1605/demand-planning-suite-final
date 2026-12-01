# Demand Planning Suite (Streamlit)

Desktop web app in three steps: **1. Data → 2. Explore → 3. Forecast & Decide**. The sidebar shows the progress; the planner can go back at any time. A tick means a step was opened, not that it was checked.

| Step | What the planner does |
|---|---|
| 1. Data | Uploads the file, checks the structure found, confirms unusual findings, reads how data issues are handled |
| 2. Explore | Sees key figures, sales and price history and peak weeks per product; opens comparisons on demand |
| 3. Forecast & Decide | Picks a period (4, 8 or 13 weeks) and a series, reads the suggested number and warnings, can choose another forecast method, checks reliability and past price cuts if needed, saves a decision, exports the report. After a reload, restores decisions from the decision log |

The sidebar also has a background colour choice: Light, Night, Red, Pink, Sea blue. The choice is kept in the page address (`?theme=Night`). Colours do not change the exported report, which is always white for printing.

## Run on your own computer
Tested with Python 3.13.

    pip install -r requirements.txt
    streamlit run app.py

The browser opens at http://localhost:8501.

## Deploy as a website (Streamlit Community Cloud)
1. Put the contents of this folder in a GitHub repository, including the `.streamlit` folder. Do **not** add the data file.
2. On share.streamlit.io choose "Create app", select the repository, set the main file to `app.py` and under advanced settings pick the Python version used in testing (3.13).
3. Open the app, upload the data file and run through all three steps, try Night mode and export a report before sharing the link.

Check who can open the link: the planner's uploaded file is processed on the hosting server.

## Input
One Excel file (.xls or .xlsx, at most 10 MB). The app's start page offers an example file.
- Sheet 1 = unit sales, sheet 2 = prices. Row 1 = headers: `Week`, then one column per series named `Region Product` (single spaces; the last word is the product), same in both sheets.
- One row per week, 7 days apart. Real Excel dates, non-negative numbers without currency signs or thousands separators.
- Leave future weeks blank. Future prices are not used.
- At least 39 weeks of history for forecasting; 26 usable weeks per series.

### File checks
The app never corrects or fills values on import. (The forecast carries the last price forward over a missing price.)

| Level | Cases |
|---|---|
| Blocked, with sheet, column and row where possible | Unreadable file, fewer than two sheets, no `Week` column in row 1, bad or duplicate dates, steps other than 7 days, different weeks or columns in the sheets, bad series names (including total or comment columns without a space), text or negative numbers |
| Must be confirmed before Forecast & Decide (banner on Explore) | Sheets possibly swapped (works when sales are whole numbers and prices have decimals), zeros at the end for most series, names containing "total", "sum", "all" or similar, a value more than 5 times the next highest in its column, blank sales inside the history |
| Shown on the Data page | Missing prices, zero-sales weeks, series that cannot be used |

These checks do not prove the data is right. Smaller outliers, wrong but plausible numbers, and swapped sheets with both sheets in whole numbers (or both in decimals) are not detected. The checks are part of the web app; the command line does not run them.

## Output
- **Report with charts** (one HTML file, about 5 MB, works offline): page 1 gives the answer (decided and open units, one table with a warning per series, what to check before the meeting); then one chart per series; the appendix has sales history, reliability and past price cuts, each with a one-sentence takeaway. Open it in a browser and use "Print or save as PDF" (A4; 10 pages on the case data).
- **Decision log (CSV)**: download it before closing the page. After a reload, upload the same sales file and then the log under "Continue earlier work". The app checks the plan start week and recomputes every number; a decision whose total cannot be reproduced is not restored. Semicolon-separated files (Excel) are accepted.
- CSV: weekly plan of reviewed series, decision log with reasons, 13-week submission forecast, 52-week view, accuracy summary, selected history, unusual weeks, price-cut table.

Decisions do not change the submission file. They are kept per file and period, for the browser session only.

## Decision rules
- **Recommended method** per product: the automatic rule (lowest average error, regions pooled), plus the team's two choices in `overrides.json` when all their product names exist in the file. For a product with a new price level no method is validated, so the app calls it the default, not the best.
- **The planner can choose any of the 10 methods per series.** Each option shows its error (MAPE) and bias for that series. The choice applies to every planning period. A reason is required to save a decision made with a method other than the recommended one. A decision saved with one method is not counted while another is selected.
- Where a method's past bias is −40% or lower, the bias adjustment multiplies the forecast by 1.7 or more; the app shows this next to the number. A planning figure is not calculated when the past bias is −90% or lower.
- The submission CSV always uses the recommended methods.
- Suggested figure: bias-adjusted planning figure where it exists, otherwise the forecast. The adjustment is not independently tested.
- **Judgement only**: no backtest period, or a price-regime product whose test periods never saw the change.
- **Check first**: suggested total more than 30% from the same number of latest weeks, method no better than repeating last week, or unusual latest price. **No warning** is not proof of accuracy. Each warning comes with a "what to do" line.
- Past-error low and high (13 weeks only): forecast total scaled by the smallest and largest actual/forecast ratio of the test periods. The periods overlap; this is not a probability range.
- Price-cut cards: per product, region and discount depth; at least 5 cases; "Test" needs more than half of the cases to beat the break-even of the chosen goal (profit or revenue); below 60% is marked weak evidence. Past data, no controlled test, assumed margin.
- Explore: "Low base" when last year is below 25% of the current figure; "very high week" at 3 times the typical week; "possible stop" after 4 zero weeks. All thresholds in these two sections are judgement values.
- No order quantity or safety stock: stock, lead time and cost data are not supplied.

## Files
| File | Purpose |
|---|---|
| `app.py` | User interface |
| `forecast_logic.py` | Forecast engine and backtest; also works from the command line (see METHOD.md) |
| `promotions.py` | Price-cut analysis |
| `data_checks.py` | Import validation, quality checks, example file |
| `decisions.py` | Warnings, suggestions, decisions and price-cut cards |
| `insights.py` | Key figures and comparisons on Explore |
| `report.py` | Exported report with charts |
| `themes.py` | Background colour themes |
| `overrides.json` | The team's method choices for products 2 and 4. Delete the file for a purely generic app |
| `method_reasons.json` | The reasons shown for those two choices |
| `.streamlit/config.toml` | App settings |
| `METHOD.md` | Forecasting method and limitations |

## Checked
- The 13-week CSV downloaded from the app equals the submitted file. `forecast_logic.py` was not changed in this version.
- Full browser flow: three steps, saving decisions, own-number rules, period change, discount input limits, report export, "Next series".
- Test files with errors are rejected or need confirmation; a file with too little history shows a message instead of a forecast.
- Text contrast was measured in all five colours on all three steps: no text below 4.5:1. The interactive grid tables are drawn as images by the browser and were checked by eye only.
- Not done: a test with a real planner, other screen sizes, and browsers other than Chromium. The colour themes restyle Streamlit's page, so check them again after a Streamlit upgrade (versions are fixed in `requirements.txt`).

## Notes
- The first visit to **Forecast & Decide** for a new file took about 85 seconds in testing; a smaller hosting server may be slower. Results are then cached while the app keeps running.
- Download the report or CSVs before closing or reloading the page.
- `overrides.json` matches by product name. A different data set using the same names would pick up the same choices.
