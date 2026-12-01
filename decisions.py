"""Decision support (prescriptive layer). Transparent rules on top of the forecast and the price-cut analysis.
No stock, lead-time or cost data is supplied, so this module proposes no order quantity or safety stock."""
import io
import numpy as np, pandas as pd

CHANGE_LIMIT = 0.30      # review if the proposed 13-week total differs this much from the last 13 weeks (judgement value)
LOW_BIAS = -0.20         # used for the portfolio statement on forecasts that tended to be too low
MIN_CASES = 5            # fewer discount cases than this: no guidance

FORECAST, PLANNING = 'Forecast (submission)', 'Planning figure (bias-adjusted)'

UNTESTED, CHECK, CLEAR = 'Judgement only', 'Check first', 'No warning'

def evidence(result, tables, choice, n=13, picked=None):
    """One row per forecast series for the first n forecast weeks: totals, backtest evidence, status and reasons.
    choice = recommended {product: method}; picked = {series: method} where the planner chose another one.
    The backtest flags come from 13-week tests; the past-error range is only given for n = 13."""
    D, BT, default, F, info, fut, idx, life, order, origins = result
    fc52 = tables['Forecast_52w']
    rows = []
    for s in [s for s in order if s in F]:
        g = D[D.series == s]
        prod = g['product'].iloc[0]
        recommended = choice[prod]
        m = (picked or {}).get(s, recommended)
        bt = BT[BT.series == s]
        own = bt[bt.method == m]
        naive = bt[bt.method == 'Naive'].MAPE.mean()
        first = fc52[fc52.series == s].head(n)
        fsum = float(first.forecast_mape.sum())
        psum = float(first.forecast_planning.astype(float).sum())
        adjusted = prod not in life and pd.notna(first.backtest_bias.iloc[0]) and first.backtest_bias.iloc[0] > -0.9
        suggested = PLANNING if adjusted else FORECAST
        proposed = psum if adjusted else fsum
        recent = float(g.units.tail(n).sum())
        change = proposed / recent - 1 if recent > 0 else np.nan
        validated = len(own) > 0 and (prod not in life or bool(own.lifecycle_at_origin.any()))
        low = high = np.nan
        if validated and n == 13:
            ratio = 1 / (1 + own.bias[own.bias > -0.9])          # actual total / forecast total in each test period
            if len(ratio):
                low, high = fsum * ratio.min(), fsum * ratio.max()
        reasons, flags = [], []                    # reasons in everyday words; flags for the code
        def warn(flag, text):
            flags.append(flag); reasons.append(text)
        if not validated:
            warn('untested', 'Accuracy never tested')
        if recent == 0:
            warn('no_sales', f'No sales in the last {n} weeks')
        if pd.notna(change) and abs(change) > CHANGE_LIMIT:
            warn('change', f'{abs(change):.0%} {"higher" if change > 0 else "lower"} than the last {n} weeks')
        if m != 'Naive' and len(own) and own.MAPE.mean() >= naive:
            warn('naive', 'In past tests, no better than repeating last week')
        if bool(g.end_flag.any()):
            warn('price', 'Latest price looks unusual')
        status = UNTESTED if not validated else (CHECK if reasons else CLEAR)
        rows.append({'Series': s, 'Method': m, 'Status': status, 'Why': ' · '.join(reasons), 'Flags': ' '.join(flags),
                     'Recent total': recent, 'Forecast total': fsum, 'Planning total': psum if adjusted else np.nan,
                     'Suggested': suggested, 'Proposed total': proposed, 'Change': change,
                     'Low': low, 'High': high, 'MAPE': own.MAPE.mean() if len(own) else np.nan,
                     'Naive MAPE': naive, 'Bias': own.bias.mean() if len(own) else np.nan,
                     'Planner override': m != default[prod],
                     'Recommended': recommended, 'Own method': m != recommended,
                     'Product bias': float(first.backtest_bias.iloc[0]) if adjusted else np.nan,
                     'Adjust factor': psum / fsum if adjusted and fsum > 0 else np.nan})
    E = pd.DataFrame(rows)
    rank = {UNTESTED: 0, CHECK: 1, CLEAR: 2}
    return E.sort_values('Status', key=lambda c: c.map(rank), kind='stable').reset_index(drop=True)

SUGGESTED, MY_OWN = 'Suggested number', 'Own number'
WEAK_SHARE = 0.60        # a "test" card passing in less than this share of cases is labelled weak evidence (judgement value)

def suggestion_text(r):
    """What the planner should do next for a series, in everyday words."""
    if r.Status == CLEAR:
        return 'Use the forecast number, unless you know something the file does not show (a campaign, a stock-out, a delisting).'
    todo = []
    flags = r.Flags.split()
    if 'untested' in flags:
        todo.append('Ask sales or the product owner what they expect. Do not rely on the forecast alone')
    if 'no_sales' in flags:
        todo.append('Check that the product is still sold')
    if 'change' in flags:
        todo.append('Find out why the forecast differs so much from recent sales: season, price cuts or one-off weeks')
    if 'naive' in flags:
        todo.append('Compare the forecast with recent sales before using it')
    if 'price' in flags:
        todo.append('Check that the latest price is correct and whether it will stay')
    if r.Status == UNTESTED:
        todo.append('If you have better information, enter your own number and the reason')
    if len(todo) == 1:
        return todo[0] + '.'
    return ' '.join(f'({i}) {t}.' for i, t in enumerate(todo, 1))

def meeting_plan(tables, E, decisions, n=13):
    """decisions = {series: {'basis': SUGGESTED or MY_OWN, 'own': number or None, 'note': text}} holding only what the
    planner saved with the method currently selected. A reason is required for an own number or a method that is not
    the recommended one. Returns (weekly plan of reviewed series, log of all series, list of invalid saved decisions).
    An own total is spread over the weeks in the same proportions as the forecast."""
    fc52 = tables['Forecast_52w']
    weekly = pd.DataFrame({'Week': tables['Demand_Forecast_13w'].Week.head(n)})
    log, invalid = [], []
    other_method = set(E.Series[E['Own method']])
    for r in E.itertuples():
        s, d = r.Series, decisions.get(r.Series)
        first = fc52[fc52.series == s].head(n)
        column = 'forecast_planning' if r.Suggested == PLANNING else 'forecast_mape'
        values, basis, note = None, '', ''
        if d:
            note = (d.get('note') or '').strip()
            if d.get('basis') == MY_OWN:
                own = d.get('own')
                problem = check_own(own, note)
                if problem:
                    invalid.append(f'{s}: {problem}')
                else:
                    base = first.forecast_mape.astype(float).to_numpy()
                    share = base / base.sum() if base.sum() > 0 else np.repeat(1 / len(base), len(base))
                    values = np.diff(np.concatenate([[0], np.round(np.cumsum(share) * own)]))
                    basis = MY_OWN
            elif s in other_method and not note:
                invalid.append(f'{s}: give a reason for not using the recommended method')
            else:
                values, basis = first[column].astype(float).to_numpy(), f'{SUGGESTED}: {r.Suggested}'
        total = None
        if values is not None:
            weekly[s] = np.round(values).astype(int)
            total = int(weekly[s].sum())
        log.append({'Series': s, 'Reviewed': 'Reviewed' if total is not None else 'Not reviewed', 'Decided total': total,
                    'Basis': basis, 'Reason / note': note if total is not None else '', 'Suggested total': None,
                    'Status': r.Status, 'Warnings': r.Why, 'Method': r.Method})
    log = pd.DataFrame(log)
    if len(log):
        log['Suggested total'] = [int(round(v)) for v in E['Proposed total']]
        log['Decided total'] = log['Decided total'].astype('Int64')
    return weekly, log, invalid

LOG_COLUMNS = ['Series', 'Reviewed', 'Decided total', 'Basis', 'Reason / note', 'Method', 'Planning weeks', 'First week']

def read_log(raw):
    """Reads an exported decision log. Accepts comma or semicolon separators (Excel may re-save with semicolons)."""
    if len(raw) > 200_000:
        raise ValueError('This file is too large to be a decision log.')
    try:
        t = pd.read_csv(io.BytesIO(raw), sep=None, engine='python', encoding='utf-8-sig', dtype=str).fillna('')
    except Exception:
        raise ValueError('This file cannot be read. Use the "Decision log" CSV downloaded from this app.')
    missing = [c for c in LOG_COLUMNS if c not in t.columns]
    if missing:
        raise ValueError('This is not a decision log from this version of the app. Missing columns: ' + ', '.join(missing) + '.')
    weeks = set(t['Planning weeks'].str.strip())
    if len(weeks) != 1 or weeks.pop() not in ('4', '8', '13'):
        raise ValueError('The planning period in the file is not 4, 8 or 13 weeks.')
    return t

def entries_from_log(t, first_week, methods_available):
    """Returns (planning weeks, {series: decision}, {series: decided total in the file}, problems).
    methods_available = {series: methods that have a forecast for it}."""
    n = int(t['Planning weeks'].iloc[0])
    out, totals, problems = {}, {}, []
    file_first = pd.to_datetime(t['First week'].iloc[0], errors='coerce', format='mixed', dayfirst=False)
    if pd.isna(file_first) or file_first.normalize() != pd.Timestamp(first_week).normalize():
        raise ValueError(f'The log is for a plan starting {t["First week"].iloc[0]}, but this data forecasts from '
                         f'{pd.Timestamp(first_week):%Y-%m-%d}. Nothing was restored.')
    for row in t[t['Reviewed'].str.strip() == 'Reviewed'].to_dict('records'):
        s, method = row['Series'].strip(), row['Method'].strip()
        if s not in methods_available or method not in methods_available[s]:
            problems.append(f'{s}: this series or method does not exist for the current data')
            continue
        try:
            total = float(row['Decided total'])
            if not (0 <= total < 1e12):
                raise ValueError
        except ValueError:
            problems.append(f'{s}: the decided total is not a valid number')
            continue
        own = row['Basis'].strip() == MY_OWN
        note = row['Reason / note'].strip()
        if own and not note:
            problems.append(f'{s}: an own number needs a reason')
            continue
        out[s] = {'basis': MY_OWN if own else SUGGESTED, 'own': int(round(total)) if own else None, 'note': note, 'method': method}
        totals[s] = int(round(total))
    return n, out, totals, problems

def check_own(own, note):
    if own is None or pd.isna(own):
        return 'enter your own total'
    if own < 0:
        return 'the total cannot be negative'
    if not (note or '').strip():
        return 'give a reason for your own number'
    return None

# ------------------------------------------------------------ price cuts
def depth_bins(E):
    lo = E.discount.min()
    edges = [0.0] + [x for x in (0.30, 0.40) if x > lo + 0.01] + [1.01]
    names = []
    for a, b in zip(edges[:-1], edges[1:]):
        start = int(round(max(a, np.floor(lo * 100) / 100) * 100))
        names.append(f'{start}% or more off' if b > 1 else f'{start}–{int(round(b * 100)) - 1}% off')
    return pd.cut(E.discount, edges, right=False, labels=names)

def price_action(E, goal):
    """E = evaluable discount cases of ONE product in ONE region, with column Depth. goal = 'profit' or 'revenue'.
    Returns (kind, headline, detail) with kind in test / no / data."""
    column, word = ('gp_delta', 'profit') if goal == 'profit' else ('revenue_delta', 'revenue')
    if E.empty:
        return 'data', 'Not enough data', 'No comparable discount weeks'
    rows = [(str(d), len(g), int((g[column] > 0).sum()), g) for d, g in E.groupby('Depth', observed=True)]
    enough = [x for x in rows if x[1] >= MIN_CASES]
    few = '; '.join(f'{d}: {k} of {c}, too few' for d, c, k, _ in rows if c < MIN_CASES)
    if not enough:
        return 'data', 'Not enough data', f'Fewer than {MIN_CASES} cases at every depth ({len(E)} case{"s" if len(E) != 1 else ""} in total)'
    d, c, k, g = max(enough, key=lambda x: (x[2] / x[1], x[1]))
    other = ('revenue', 'revenue_delta') if goal == 'profit' else ('profit', 'gp_delta')
    also = f'{other[0]}: {int((g[other[1]] > 0).sum())} of {c}'
    if k / c > 0.5:
        weak = ' · weak evidence' if k / c < WEAK_SHARE else ''
        return 'test', f'Test {d}{weak}', f'{k} of {c} past cases beat {word} break-even ({also})'
    detail = f'Best depth with enough cases: {d}, {k} of {c} beat {word} break-even'
    return 'no', f"Past results don't support a price cut for {word}", detail + (f'. {few}' if few else '')

def region_comparison(E):
    """E = all evaluable cases with column region. One row per product and region."""
    rows = []
    for (p, r), g in E.groupby(['product', 'region']):
        rows.append({'Product': p, 'Region': r, 'Cases': len(g), 'Expected units': g.expected.sum(), 'Actual units': g.units.sum(),
                     'Extra units': g.units.sum() - g.expected.sum(),
                     'Extra units needed to keep revenue': (g.expected * g.revenue_breakeven).sum() - g.expected.sum(),
                     'Beat revenue break-even': f'{int((g.revenue_delta > 0).sum())} of {len(g)}',
                     'Beat profit break-even': f'{int((g.gp_delta > 0).sum())} of {len(g)}'})
    return pd.DataFrame(rows)

def same_pattern(E, product):
    """Does the revenue result repeat across the regions of a product?"""
    g = E[E['product'] == product].groupby('region').revenue_delta.agg(n='size', k=lambda s: (s > 0).sum())
    if len(g) < 2:
        return 'Only one region to look at.'
    if (g.n < MIN_CASES).any():
        return f'Too few cases in at least one region (fewer than {MIN_CASES}) to compare.'
    share = g.k / g.n
    if (share > 0.5).all():
        return 'Yes: in every region most cases beat revenue break-even.'
    if (share < 0.5).all():
        return 'Yes: in every region most cases missed revenue break-even.'
    if (share == 0.5).any():
        return 'Weak: in at least one region exactly half of the cases beat revenue break-even.'
    return 'No: the regions point in different directions.'

def product_mix(T, product):
    """In the weeks when this product was discounted, how did the other products of the same region do at regular price?"""
    rows = []
    for region, g in T.groupby('region'):
        mine = g[(g['product'] == product) & g.evaluable]
        if mine.empty:
            continue
        weeks = set(mine.Week)
        others = g[(g['product'] != product) & g.Week.isin(weeks) & (g['class'] == 'Regular') & g.expected.gt(0) & ~g.end_flag]
        def share(mask):
            total = g[mask].units.sum()
            return g[mask & (g['product'] == product)].units.sum() / total if total > 0 else np.nan
        inside = g.Week.isin(weeks)
        rows.append({'Region': region, 'Discount weeks': len(weeks),
                     'This product, actual ÷ expected (median)': mine.uplift.median(),
                     'Other products at regular price, same weeks (median)': others.uplift.median() if len(others) else np.nan,
                     'Share of region units, discount weeks': share(inside),
                     'Share of region units, other weeks': share(~inside)})
    return pd.DataFrame(rows)
