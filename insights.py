"""Descriptive figures for the Data and Explore steps. Generic: no product, region or date is hardcoded."""
import numpy as np, pandas as pd

H = 13                    # weeks in a comparison window
LOW_BASE = 0.25           # last year's total below this share of the current total: show units, not a percentage (judgement value)
HIGH_WEEK = 3             # a week at or above this multiple of the series' median selling week is listed as unusual
STOP_WEEKS = 4            # this many zero weeks at the end: listed as a possible stop (judgement value)
YEAR = pd.Timedelta(weeks=52)

def _window(g, weeks):
    """Units of the given weeks, or None if the history does not cover all of them."""
    s = g.set_index('Week').units.reindex(pd.DatetimeIndex(weeks))
    return None if s.isna().any() else float(s.sum())

def ahead_weeks(last, n=H):
    return pd.DatetimeIndex([last + pd.Timedelta(weeks=i + 1) for i in range(n)])

def key_figures(g, last):
    """g = one series of prepared history. last = latest week in the data."""
    recent = pd.DatetimeIndex(g.Week.tail(H))
    now = float(g.units.tail(H).sum())
    before = float(g.units.iloc[-2 * H:-H].sum()) if len(g) >= 2 * H else None
    ly = _window(g, recent - YEAR) if len(recent) == H else None
    year = g.tail(52)
    peak = year.loc[year.units.idxmax()]
    typical, price = float(year.units.median()), float(year.price.median())
    return dict(
        now=now, before=before, ly=ly,
        vs_before=now / before - 1 if before else None,
        low_base=ly is not None and now > 0 and ly < LOW_BASE * now,
        vs_ly=now / ly - 1 if ly else None,
        ahead_ly=_window(g, ahead_weeks(last) - YEAR), ahead_ly_weeks=ahead_weeks(last) - YEAR,
        avg4=float(g.units.tail(4).mean()), prev4=float(g.units.iloc[-8:-4].mean()) if len(g) >= 8 else None,
        peak_week=peak.Week, peak_units=float(peak.units),
        peak_vs_typical=float(peak.units) / typical if typical > 0 else None,
        peak_price_vs_typical=float(peak.price) / price - 1 if price > 0 and pd.notna(peak.price) else None)

def shares(D):
    """Share of units by product group: over the history the app uses, and over the last 52 weeks."""
    last = D.Week.max()
    a = D.groupby('product').units.sum()
    b = D[D.Week > last - YEAR].groupby('product').units.sum()
    t = pd.DataFrame({'Units, history used': a, 'Share, history used': a / a.sum(),
                      'Units, last 52 weeks': b, 'Share, last 52 weeks': b / b.sum()})
    return t.sort_values('Share, history used', ascending=False).rename_axis('Product').reset_index()

def regional(D, region_of):
    t = D.assign(region=D.series.map(region_of)).pivot_table(index='product', columns='region', values='units', aggfunc='sum')
    share = t.div(t.sum(axis=1), axis=0)
    out = pd.DataFrame({'Product': t.index})
    for r in t.columns:
        out[f'{r} units'] = t[r].to_numpy()
        out[f'{r} share'] = share[r].to_numpy()
    return out

def variability(D):
    """Last 52 weeks per series. Variation = standard deviation / mean: higher means spikier."""
    rows = []
    for s, g in D.groupby('series'):
        y = g.tail(52).units
        if len(y) >= 26 and y.mean() > 0:
            med = y.median()
            rows.append({'Series': s, 'Variation': y.std() / y.mean(), 'Highest ÷ typical week': y.max() / med if med > 0 else np.nan,
                         'Typical week (units)': med})
    return pd.DataFrame(rows).sort_values('Variation').reset_index(drop=True)

def month_profile(g):
    t = g.assign(m=g.Week.dt.month).groupby('m').agg(avg=('units', 'mean'), weeks=('units', 'size'))
    return t.reindex(range(1, 13))

def starts_and_gaps(L, D):
    """What the weekly history shows about starts, zero-sales gaps and stops. It cannot prove a launch or a withdrawal."""
    hist = L[L.units.notna()]
    first_week = hist.Week.min()
    rows = []
    for s, g in hist.groupby('series', sort=False):
        g = g.sort_values('Week')
        pos = g[g.units > 0]
        if pos.empty:
            rows.append({'Series': s, 'What the history shows': 'No sales in the file'}); continue
        after = g[g.Week >= pos.Week.iloc[0]]
        runs, n = [], 0
        for v in after.units:
            if v == 0:
                n += 1
            elif n:
                runs.append(n); n = 0
        end = n
        used = D[D.series == s]
        notes = []
        if pos.Week.iloc[0] > first_week:
            notes.append('first sales after the file starts (possible launch)')
        if runs:
            notes.append(f'{len(runs)} gap(s) after which sales resumed (longest {max(runs)} week(s))')
        if end >= STOP_WEEKS:
            notes.append(f'no sales in the last {end} weeks (possible stop)')
        elif end:
            notes.append(f'zero in the last {end} week(s), too short to call a stop')
        if len(used) and used.regime.max() > 0:
            notes.append('lasting price change, check for a new sales pattern')
        rows.append({'Series': s, 'First sales': pos.Week.iloc[0].date(),
                     'Used by the app from': used.Week.min().date() if len(used) else None,
                     'Last sales': pos.Week.iloc[-1].date(),
                     'What the history shows': '; '.join(notes) if notes else 'sells throughout, no gaps'})
    return pd.DataFrame(rows)

def unusual_weeks(L, D):
    hist = L[L.units.notna()].sort_values(['position', 'Week'])
    end = set(zip(D[D.end_flag].series, D[D.end_flag].Week))
    rows = []
    for s, g in hist.groupby('series', sort=False):
        med = g.units[g.units > 0].median()
        for r in g.itertuples():
            why = []
            if pd.notna(med) and r.units >= HIGH_WEEK * med:
                why.append(f'sales {r.units / med:.1f}× the typical selling week')
            if r.units == 0:
                why.append('zero sales')
            if pd.isna(r.price):
                why.append('no price' + (' although units were sold' if r.units > 0 else ''))
            if (s, r.Week) in end:
                why.append('last price far from recent weeks')
            if why:
                rows.append({'Series': s, 'Week': r.Week.date(), 'Units': r.units, 'Price': r.price, 'Why listed': '; '.join(why)})
    return pd.DataFrame(rows, columns=['Series', 'Week', 'Units', 'Price', 'Why listed'])
