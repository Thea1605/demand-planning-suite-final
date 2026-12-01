"""Import validation and data quality checks."""
import io
import numpy as np, pandas as pd

SPIKE_FACTOR = 5          # a value this many times the second-largest value of its column is treated as suspicious
END_ZERO_SHARE = 0.8      # share of series at zero that makes a final week look like a filled-in future week
TOTAL_WORDS = {'total', 'totals', 'sum', 'all', 'grand', 'overall'}
MAX_LISTED = 5

def _rows(mask):
    """Excel row numbers (header = row 1) for the True positions of a mask."""
    r = [str(i + 2) for i in np.flatnonzero(np.asarray(mask))]
    return ', '.join(r[:MAX_LISTED]) + (f' and {len(r) - MAX_LISTED} more' if len(r) > MAX_LISTED else '')

def _fail(errors):
    if errors:
        shown = errors[:12]
        if len(errors) > 12:
            shown.append(f'{len(errors) - 12} further problems not shown.')
        raise ValueError('\n'.join(f'- {e}' for e in shown))

def read_sheets(data):
    """Returns (units, prices) as wide tables. Raises ValueError listing every blocking problem found, with its
    location. Nothing in the file is corrected or filled in here."""
    try:
        x = pd.ExcelFile(io.BytesIO(data))
        if len(x.sheet_names) < 2:
            _fail(['The workbook needs two sheets: sheet 1 = unit sales, sheet 2 = prices.'])
        sheets = [pd.read_excel(x, n) for n in x.sheet_names[:2]]
        heads = [pd.read_excel(x, n, header=None, nrows=1) for n in x.sheet_names[:2]]
    except ValueError as e:
        if str(e).startswith('- '):
            raise
        _fail(['The file could not be read as an Excel workbook (.xls or .xlsx).'])
    except Exception:
        _fail(['The file could not be read as an Excel workbook (.xls or .xlsx).'])
    S, P = sheets
    labels = [f'Sheet 1 "{x.sheet_names[0]}"', f'Sheet 2 "{x.sheet_names[1]}"']
    errors = []
    for label, t, head in zip(labels, sheets, heads):
        if 'Week' not in t.columns:
            _fail([f'{label}: there is no column called exactly "Week" in row 1. Check the spelling and capital letter, and '
                   'remove any title rows above the column headers.'])
        if not len(t):
            _fail([f'{label}: there are no data rows.'])
        names_in_file = head.iloc[0].dropna().astype(str)
        for n in names_in_file[names_in_file.duplicated()].unique():
            errors.append(f'{label}: the column name "{n}" appears more than once.')
    _fail(errors)
    # dates
    for label, t in zip(labels, sheets):
        raw = t.Week
        week = pd.to_datetime(raw, errors='coerce') if not pd.api.types.is_numeric_dtype(raw) else pd.Series(pd.NaT, index=t.index)
        if week.isna().any():
            errors.append(f'{label}, column "Week": missing or unreadable date in row(s) {_rows(week.isna())}. Use real Excel '
                          'dates and delete blank rows.')
        elif week.duplicated(keep=False).any():
            errors.append(f'{label}, column "Week": the same week appears more than once (rows {_rows(week.duplicated(keep=False))}).')
        t['Week'] = week
    _fail(errors)
    # series names
    cols = {c for t in sheets for c in t.columns if c != 'Week'}
    if set(S.columns) != set(P.columns):
        errors.append('Both sheets need the same series columns. Only in one sheet: '
                      + ', '.join(f'"{c}"' for c in sorted(map(str, set(S.columns) ^ set(P.columns)))))
    if not cols:
        errors.append('No series columns found next to "Week".')
    for c in sorted(map(str, cols)):
        parts = c.split(' ')
        if len(parts) < 2 or '' in parts:
            errors.append(f'Column "{c}": the name must be "Region Product" with single spaces and none at the start or end, '
                          'for example "North 1". Remove total or comment columns.')
        elif parts[0].isdigit() and not parts[-1].isdigit():
            errors.append(f'Column "{c}": the name looks reversed. Put the region first and the product last ("North 1").')
    _fail(errors)
    # numbers
    for label, t in zip(labels, sheets):
        for c in t.columns.drop('Week'):
            num = pd.to_numeric(t[c], errors='coerce')
            text = num.isna() & t[c].notna()
            if text.any():
                example = t[c][text].iloc[0]
                errors.append(f'{label}, column "{c}": not a number in row(s) {_rows(text)} (for example "{example}"). Remove '
                              'currency signs and thousands separators.')
            if (num < 0).any():
                errors.append(f'{label}, column "{c}": negative value in row(s) {_rows(num < 0)}.')
            if np.isinf(num).any():
                errors.append(f'{label}, column "{c}": infinite value in row(s) {_rows(np.isinf(num))}.')
            t[c] = num
    _fail(errors)
    # weekly calendar
    if set(S.Week) != set(P.Week):
        diff = sorted(set(S.Week) ^ set(P.Week))
        _fail([f'Both sheets need the same weeks. {len(diff)} date(s) appear in only one sheet, first: {diff[0]:%d %b %Y}.'])
    w = pd.Series(sorted(S.Week))
    step = w.diff().dt.days
    bad = step.notna() & (step != 7)
    if bad.any():
        where = '; '.join(f'{w[i - 1]:%d %b %Y} to {w[i]:%d %b %Y} ({int(step[i])} days)' for i in w.index[bad][:MAX_LISTED])
        _fail([f'The data must have one row per week, 7 days apart. {int(bad.sum())} step(s) differ: {where}. Add a row for each '
               'missing week (leave unknown values blank), or total daily data into weeks first.'])
    return S.sort_values('Week'), P.sort_values('Week')

def history(S, P):
    """Rows up to the last week with any sales value."""
    series = [c for c in S.columns if c != 'Week']
    u, p = S.set_index('Week')[series].astype(float), P.set_index('Week')[series].astype(float)
    has = u.notna().any(axis=1)
    if not has.any():
        _fail(['The sales sheet contains no sales values.'])
    last = has[has].index.max()
    return u.loc[:last], p.loc[:last]

def suspicions(S, P):
    """Findings that may be real or may be an input mistake. The planner must confirm them before forecasting."""
    hu, hp = history(S, P)
    out = []
    whole = lambda t: float((t.stack().dropna() % 1 == 0).mean()) if t.stack().notna().any() else 0.0
    if whole(hu) < 0.5 and whole(hp) > 0.9:
        out.append('**The two sheets may be in the wrong order.** Sheet 1 (read as unit sales) has mostly decimal numbers, '
                   'sheet 2 (read as prices) mostly whole numbers.')
    zero_share = hu.eq(0).sum(axis=1) / hu.notna().sum(axis=1).replace(0, np.nan)
    n = 0
    for v in zero_share.iloc[::-1]:
        if not v >= END_ZERO_SHARE:
            break
        n += 1
    if n >= 2 or (n == 1 and zero_share.iloc[-1] == 1):
        out.append(f'**The last {n} week(s) show zero sales for most series** (from {hu.index[-n]:%d %b %Y}). If these are future '
                   'weeks, leave the cells blank; zeros are read as real sales.')
    totals = [c for c in hu.columns if TOTAL_WORDS & {part.lower() for part in c.split()}]
    if totals:
        out.append('**These columns look like totals:** ' + ', '.join(totals) + '. A total column is forecast as if it were a product.')
    for label, t in (('sales', hu), ('price', hp)):
        for c in t.columns:
            top = t[c].dropna().nlargest(2)
            if len(top) == 2 and top.iloc[1] > 0 and top.iloc[0] > SPIKE_FACTOR * top.iloc[1]:
                out.append(f'**Extreme {label} value:** {c}, week {top.index[0]:%d %b %Y}: {top.iloc[0]:,.0f}, more than '
                           f'{SPIKE_FACTOR} times the next highest ({top.iloc[1]:,.0f}).')
    gaps = {}
    for c in hu.columns:
        first = hu[c].first_valid_index()
        if first is not None:
            miss = hu[c].loc[first:]
            miss = miss[miss.isna()]
            if len(miss):
                gaps[c] = miss.index
    if gaps:
        text = '; '.join(f'{c}: {len(i)} week(s), first {i[0]:%d %b %Y}' for c, i in list(gaps.items())[:MAX_LISTED])
        more = f'; and {len(gaps) - MAX_LISTED} more series' if len(gaps) > MAX_LISTED else ''
        out.append(f'**Sales are blank inside the history:** {text}{more}. The forecast skips blank weeks and treats the weeks '
                   'around them as consecutive. A series that is blank in the latest week gets no forecast.')
    return out

def template():
    """Small example workbook in the required layout. All values are invented."""
    weeks = pd.date_range('2025-01-06', periods=4, freq='7D')
    sales = pd.DataFrame({'Week': weeks, 'North A': [120, 135, 128, None], 'South A': [98, 104, 110, None]})
    price = pd.DataFrame({'Week': weeks, 'North A': [19.90, 19.90, 17.50, None], 'South A': [20.50, 20.50, 18.20, None]})
    b = io.BytesIO()
    with pd.ExcelWriter(b, engine='openpyxl', datetime_format='YYYY-MM-DD') as w:
        for name, t in (('Sales', sales), ('Prices', price)):
            t.to_excel(w, sheet_name=name, index=False)
            w.sheets[name].column_dimensions['A'].width = 14
    return b.getvalue()

def quality(S, P):
    """Overall checks (name, status, detail) and one row per series."""
    series = [c for c in S.columns if c != 'Week']
    u, p = S.set_index('Week')[series].astype(float), P.set_index('Week')[series].astype(float)
    has_sales = u.notna().any(axis=1)
    last = has_sales[has_sales].index.max()
    hu, hp = u.loc[:last], p.loc[:last]
    gaps = int((hu.index.to_series().diff().dropna() != pd.Timedelta(weeks=1)).sum())
    checks = [
        ('History', 'Info', f'{len(hu)} weeks, {hu.index.min():%d %b %Y} to {last:%d %b %Y}, {len(series)} series'),
        ('Empty future rows', 'Info', f'{len(u) - len(hu)} rows after the last week with sales (not used as history)'),
        ('Weekly spacing', 'Check' if gaps else 'OK', f'{gaps} places where the step is not 7 days'),
        ('Missing sales inside history', 'Check' if hu.isna().sum().sum() else 'OK',
         f'{int(hu.isna().sum().sum())} series-weeks'),
        ('Missing prices inside history', 'Check' if hp.isna().sum().sum() else 'OK',
         f'{int(hp.isna().sum().sum())} series-weeks (forecast: last price carried forward; price cuts: skipped)'),
        ('Sales without a price', 'Check' if (hu.gt(0) & hp.isna()).sum().sum() else 'OK',
         f'{int((hu.gt(0) & hp.isna()).sum().sum())} series-weeks'),
        ('Zero-sales weeks', 'Check' if hu.eq(0).sum().sum() else 'OK', f'{int(hu.eq(0).sum().sum())} series-weeks'),
    ]
    rows = []
    for c in series:
        s = hu[c]
        med = s[s > 0].median()
        rows.append({'Series': c, 'Weeks with sales > 0': int(s.gt(0).sum()), 'Missing sales': int(s.isna().sum()),
                     'Zero-sales weeks': int(s.eq(0).sum()), 'Missing prices': int(hp[c].isna().sum()),
                     'Median units': med, 'Weeks ≥ 3x median': int((s >= 3 * med).sum()),
                     'Lowest price': hp[c].min(), 'Highest price': hp[c].max()})
    return checks, pd.DataFrame(rows)
