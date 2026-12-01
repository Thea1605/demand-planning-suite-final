"""Price-cut analysis (descriptive, retrospective). Generic: no product, region or date is hardcoded.
Rules follow the C_Settings sheet of the Task C workbook, except that price regimes and the excluded final week come
from forecast_logic.prepare() instead of fixed Product 5 dates."""
import numpy as np, pandas as pd
from pandas.tseries.holiday import USThanksgivingDay

QUANTILE, DISCOUNT, MIN_REF, MIN_BASE, MIN_SEASON, CAP = 0.75, 0.20, 6, 3, 3, (1/3, 3)

def event_labels(weeks):
    """Monday labels that may contain Black Friday or Cyber Monday, whether the label marks the start or end of a week."""
    weeks = pd.DatetimeIndex(sorted(weeks))
    out = set()
    for th in USThanksgivingDay.dates(weeks[0] - pd.Timedelta(days=30), weeks[-1] + pd.Timedelta(days=30)):
        for day in (th + pd.Timedelta(days=1), th + pd.Timedelta(days=4)):
            for w in weeks:
                if -6 <= (day - w).days <= 6:
                    out.add(w)
    return out

def analyse(D, discount=DISCOUNT, quantile=QUANTILE):
    """D = output of forecast_logic.prepare(). One row per eligible series-week with reference, class, baseline."""
    T = D[['series', 'product', 'Week', 'units', 'price', 'regime', 'end_flag']].copy().reset_index(drop=True)
    T['region'] = T.series.str.rsplit(' ', n=1).str[0]
    events = event_labels(T.Week.unique())
    T['event'] = T.Week.isin(events)
    T['reference'] = np.nan
    for _, g in T.groupby('series'):
        for i, r in g.iterrows():
            prior = g[(g.Week < r.Week) & (g.Week >= r.Week - pd.Timedelta(weeks=13)) & (g.regime == r.regime)].price.dropna()
            if len(prior) >= MIN_REF:
                T.at[i, 'reference'] = prior.quantile(quantile)
    T['discount'] = 1 - T.price / T.reference
    T['class'] = np.where(T.reference.isna() | T.price.isna(), 'Not classified',
                          np.where(T.discount >= discount - 1e-12, 'Discount', 'Regular'))
    regular = (T['class'] == 'Regular') & ~T.event & ~T.end_flag
    T['local_baseline'] = np.nan
    for _, g in T.groupby('series'):
        cand = g[regular.loc[g.index]]
        for i, r in g.iterrows():
            for half in (8, 13):
                near = cand[((cand.Week - r.Week).abs() <= pd.Timedelta(weeks=half)) & (cand.Week != r.Week)
                            & (cand.regime == r.regime)]
                if len(near) >= MIN_BASE:
                    T.at[i, 'local_baseline'] = near.units.median()
                    break
    T['ratio'] = (T.units / T.local_baseline).clip(*CAP)
    pool = T[regular & T.ratio.notna()]
    T['season_factor'] = 1.0
    for i, r in T.iterrows():
        same = pool[(pool.series == r.series) & (pool.regime == r.regime)
                    & (pool.Week.dt.month == r.Week.month) & (pool.index != i)]
        if len(same) >= MIN_SEASON:
            T.at[i, 'season_factor'] = same.ratio.mean()
    T['expected'] = T.local_baseline * T.season_factor
    T['uplift'] = T.units / T.expected
    T['evaluable'] = (T['class'] == 'Discount') & T.expected.notna() & ~T.end_flag
    T['revenue_breakeven'] = 1 / (1 - T.discount)
    T['revenue_delta'] = T.price * T.units - T.reference * T.expected
    return T

def with_margin(T, margin):
    """margin = assumed gross margin at the regular price (no cost data is supplied)."""
    T = T.copy()
    cost = T.reference * (1 - margin)
    T['gp_delta'] = (T.price - cost) * T.units - (T.reference - cost) * T.expected
    T['gp_breakeven'] = np.where(T.discount < margin, margin / (margin - T.discount), np.nan)
    return T

def summary(T, margin):
    e = with_margin(T, margin)
    e = e[e.evaluable]
    return dict(discount_weeks=int((T['class'] == 'Discount').sum()), evaluable=len(e),
                revenue_pass=int((e.revenue_delta > 0).sum()), gp_pass=int((e.gp_delta > 0).sum()),
                revenue_delta=float(e.revenue_delta.sum()), gp_delta=float(e.gp_delta.sum()))
