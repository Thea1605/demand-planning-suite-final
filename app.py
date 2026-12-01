"""Demand planning suite: 1 Data -> 2 Explore -> 3 Forecast & Decide.   Run:  streamlit run app.py"""
import hashlib, io, json, pathlib
import numpy as np, pandas as pd, streamlit as st
import plotly.graph_objects as go
import forecast_logic as fl, promotions as pm, data_checks as dc, decisions as dx, insights as ins, report, themes

st.set_page_config(page_title='Demand Planning Suite', layout='wide')
COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17']
INK, MUTED = '#191919', '#8a8a8a'
DARK, ACCENT = False, '#257de0'          # set from the chosen colour theme
HERE = pathlib.Path(__file__).parent
STEPS = [('Data', 'Upload your sales file, check it for errors and confirm anything unusual.'),
         ('Explore', 'View sales and price history by product to spot patterns.'),
         ('Forecast & Decide', 'Read the forecast, check warnings and price-cut evidence, decide your number and export the report.')]
PRICE_METHODS = ('Regression (price)', 'ARIMAX (price)', 'Combination')

# ------------------------------------------------------------ cached computations (keyed by file content)
@st.cache_data(show_spinner=False)
def load(data):
    S, P = dc.read_sheets(data)
    L = fl.load_raw(io.BytesIO(data))
    D = fl.prepare(L)
    return S, P, L, D, dc.quality(S, P), dc.suspicions(S, P)

@st.cache_data(show_spinner=False)
def promo(data, discount):
    return pm.analyse(load(data)[3], discount=discount)

@st.cache_data(show_spinner=False)
def engine(data):
    return fl.run(io.BytesIO(data))

@st.cache_data(show_spinner=False)
def forecast_at(data, origin, series):
    """Forecast of every method as it would have been made just before `origin` (same steps as the backtest)."""
    L, D = load(data)[2], load(data)[3]
    weeks = [pd.Timestamp(w) for w in sorted(D.Week.unique())]
    i = weeks.index(pd.Timestamp(origin))
    tw = weeks[i:i + 13]
    tr = fl.prepare(L[L.Week < tw[0]])
    g = tr[tr.series == series]
    prod = g['product'].iloc[0]
    fc, _ = fl.forecast_all(g, tw, fl.seasonal_index(tr), fl.is_lifecycle(tr[tr['product'] == prod]))
    return tw, fc

# ------------------------------------------------------------ helpers
ss = st.session_state

def chart(fig, title, ytitle, height=340):
    st.markdown(f'**{title}**')
    mode = fig.layout.hovermode or 'x unified'
    fig.update_layout(height=height, template='plotly_dark' if DARK else 'plotly_white', hovermode=mode, margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation='h', y=1.02, yanchor='bottom', x=0), yaxis_title=ytitle, font=dict(color=INK),
                      paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)')
    st.plotly_chart(fig, width='stretch', theme=None)

def line(x, y, name, color, width=2, dash=None, fmt=',.0f'):
    return go.Scatter(x=x, y=y, name=name, mode='lines', line=dict(color=color, width=width, dash=dash),
                      hovertemplate='%{y:' + fmt + '}')

def table(t, formats=None, **kw):
    st.dataframe(t.style.format(formats or {}, na_rep='–'), hide_index=True, width='stretch', height='content', **kw)

def wide_table(t, formats=None):
    """A static table that wraps long text, so that no column is hidden off screen."""
    first = t.columns[0]                                  # shown as the row label, so no row numbers appear
    st.table(t.set_index(first).style.format({k: v for k, v in (formats or {}).items() if k != first}, na_rep='–'))

def euro(v):
    return ('+' if v >= 0 else '−') + f'€{abs(v):,.0f}'

def signed(v):
    return ('+' if v >= 0 else '−') + f'{abs(v):.0%}'

def trend(v, text):
    return f":{'green' if v >= 0 else 'red'}[{'📈' if v >= 0 else '📉'} **{signed(v)}**] {text}"

def to_csv(t):
    return t.to_csv(index=False).encode()

def names(D):
    """Series -> (region, product), in the column order of the uploaded file."""
    t = D[['series', 'product', 'position']].drop_duplicates('series').sort_values('position')
    return {r.series: (r.series.rsplit(' ', 1)[0], r.product) for r in t.itertuples()}

def kept(key, default, options=None):
    """Keeps a widget value when the planner leaves a step and comes back. Call before the widget, then remember(key)."""
    if key not in ss:
        ss[key] = ss.get('keep_' + key, default)
    if options is not None:
        value = ss[key]
        bad = any(v not in options for v in value) if isinstance(value, list) else value not in options
        if bad:
            ss[key] = default
    return key

def remember(key):
    ss['keep_' + key] = ss[key]

def goto(step):
    ss['step'] = step

def next_button(label, step):
    st.divider()
    st.button(label, type='primary', on_click=goto, args=(step,))

def confirmed(data, key):
    return not load(data)[5] or key in ss.get('confirmed', set())

def review(data, key):
    """Shows suspicious findings with a confirmation box. Returns True when there is nothing left to confirm."""
    found = load(data)[5]
    if not found:
        return True
    st.warning('**Please check these points.** The app has not changed any value.\n\n' + '\n'.join(f'- {f}' for f in found))
    done = ss.setdefault('confirmed', set())
    ok = st.checkbox('I have checked these points and want to continue with the file as it is', value=key in done,
                     key=f'confirm_{key}_{ss["step"]}')
    (done.add if ok else done.discard)(key)
    return ok

# ------------------------------------------------------------ 1. Data
def page_data(data, key):
    S, P, L, D, (checks, per_series), _ = load(data)
    st.header('Data')
    hu = dc.history(S, P)[0]
    N = names(D)
    ok = review(data, key)
    if ok:
        st.success('**✓ Valid file**')
    st.write('Please check that the structure below matches your file.')
    all_names = [c for c in S.columns if c != 'Week']
    regions = list(dict.fromkeys(c.rsplit(' ', 1)[0] for c in all_names))
    products = list(dict.fromkeys(c.rsplit(' ', 1)[1] for c in all_names))
    future = len(S) - len(hu)
    rows = [('Sheet 1', 'Weekly sales (units)'), ('Sheet 2', 'Weekly prices'),
            ('Matching', 'Sales and prices matched by week, region and product group'),
            ('Sales history', f'{len(hu)} weeks, week dates {hu.index.min():%Y-%m-%d} to {hu.index.max():%Y-%m-%d}'),
            ('Future weeks', f'{future} week(s) with no sales yet' if future else 'None'),
            ('Regions', ', '.join(regions)), ('Product groups', ', '.join(products)),
            ('Series', f'{len(N)} usable of {len(all_names)}: ' + ', '.join(all_names))]
    st.table(pd.DataFrame(rows, columns=['Item', 'Found in your file']).set_index('Item'))
    attention = sum(status == 'Check' for _, status, _ in checks)
    if attention:
        st.markdown(f'**{attention} quality check(s) need your attention.** See the details below.')
    unusable = [c for c in all_names if c not in N]
    if unusable:
        st.warning('Not usable (no four consecutive weeks with sales and a price): ' + ', '.join(unusable))

    hist = L[L.units.notna()]
    with st.expander('How we handled data issues'):
        counts = {name: detail for name, _, detail in checks}
        flagged = [(name, detail) for name, status, detail in checks if status == 'Check']
        if flagged:
            st.markdown('**Checks that need your attention**')
            st.table(pd.DataFrame(flagged, columns=['Check', 'Found']).set_index('Check'))
            st.markdown('**All data issues and what the app does with them**')
        issues = pd.DataFrame([
            ('Missing prices', int(hist.price.isna().sum()),
             'Forecast: the last recorded price is carried forward. Price cuts: the week is not classified and is skipped.'),
            ('Sales without a price', int((hist.units.gt(0) & hist.price.isna()).sum()),
             'The sales are kept. The price is treated as missing, as above.'),
            ('Zero sales', int(hist.units.eq(0).sum()),
             'Kept as real sales. A series is used from the first week that opens four consecutive weeks with sales and a price; '
             'earlier weeks are left out. Accuracy tests skip weeks with zero actual sales.'),
            ('Missing sales inside the history', int(hu.isna().sum().sum()), 'Left out, not filled in.'),
            ('Very high weeks', int((ins.unusual_weeks(L, D)['Why listed'].str.contains('typical')).sum()),
             'Kept in the forecast. Weeks that may contain Black Friday or Cyber Monday are left out of the price-cut baseline.'),
            ('Lasting price change of more than 50%', int(D.groupby('series').regime.max().gt(0).sum()),
             'Counted in series. The product is forecast from its latest price level when there are enough weeks.'),
            ('Last week with an unusual price', int(D.end_flag.sum()),
             'Counted in series. The week is left out of the price-cut results and stays in the forecast.'),
        ], columns=['Issue', 'Cases', 'What the app does'])
        st.table(issues.set_index('Issue'))
        st.write('Cases are counted by series and week unless stated. The file does not say whether a week date marks the start '
                 'or the end of the week.')
        st.write(f'Weekly spacing: {counts.get("Weekly spacing", "")}.')
        st.write('**By series**')
        used = D.groupby('series').Week.min()
        t = per_series.copy()
        t['Used from'] = t.Series.map(used).dt.strftime('%Y-%m-%d').fillna('not usable')
        table(t[['Series', 'Used from', 'Weeks with sales > 0', 'Missing sales', 'Zero-sales weeks', 'Missing prices']],
              column_config={'Used from': st.column_config.Column(help='First of four consecutive weeks with sales and a price')})
    with st.expander('Unusual weeks'):
        u = ins.unusual_weeks(L, D)
        st.write(f'{len(u)} series-weeks are listed. "Very high" means at least {ins.HIGH_WEEK} times the typical selling week '
                 'of that series. Listing a week does not mean it is wrong.')
        st.dataframe(u.style.format({'Units': '{:,.0f}', 'Price': '€{:.2f}'}, na_rep='–'), hide_index=True, width='stretch')
        st.download_button('Download unusual weeks (CSV)', to_csv(u), 'unusual_weeks.csv', 'text/csv', on_click='ignore')
    if ok:
        next_button('Next: Explore sales →', 1)

# ------------------------------------------------------------ 2. Explore
def page_explore(data):
    L, D = load(data)[2], load(data)[3]
    N = names(D)
    last = D.Week.max()
    st.header('Explore')
    regions = list(dict.fromkeys(r for r, _ in N.values()))
    products = sorted({p for _, p in N.values()})
    c1, c2 = st.columns([1, 2])
    product = c1.selectbox('Product', products, key=kept('product', products[0], products))
    chosen = c2.multiselect('Regions', regions, key=kept('regions', regions[:6], regions))
    remember('product'); remember('regions')
    if len(chosen) > 6:
        st.info('Showing the first six regions.'); chosen = chosen[:6]
    series = [s for s, (r, p) in N.items() if p == product and r in chosen]
    G = D[D.series.isin(series)]
    if G.empty:
        st.warning('No usable history for this selection.'); return
    if ss.get('keep_series') not in series:
        ss['keep_series'] = series[0]
        ss.pop('series', None)

    color = {s: COLORS[regions.index(N[s][0]) % 6] for s in series}
    K = {}
    for s in series:
        g = D[D.series == s]
        if len(g) < ins.H or g.Week.max() < last:
            st.info(f'{s}: fewer than {ins.H} usable weeks up to the latest week, so no key figures.'); continue
        k = K[s] = ins.key_figures(g, last)
        st.subheader(f'{s}: {k["now"]:,.0f} units in the last {ins.H} weeks')
        a, b, c = st.columns(3)
        with a.container(border=True):
            st.markdown('**Compared with**')
            if k['ly'] is None:
                st.markdown('No data for the same weeks last year')
            elif k['low_base'] or k['vs_ly'] is None:
                st.markdown(f'⚠️ **Low base** last year: {k["ly"]:,.0f} units in the same weeks')
            else:
                st.markdown(trend(k['vs_ly'], 'vs same weeks last year'))
            if k['vs_before'] is None:
                st.markdown(f'No comparison with the previous {ins.H} weeks')
            else:
                st.markdown(trend(k['vs_before'], f'vs previous {ins.H} weeks'))
        with b.container(border=True):
            w = k['ahead_ly_weeks']
            st.metric(f'Coming {ins.H} weeks, last year', '–' if k['ahead_ly'] is None else f'{k["ahead_ly"]:,.0f} units')
            st.write(f'Week dates {w[0]:%d %b %Y} to {w[-1]:%d %b %Y}')
        with c.container(border=True):
            st.metric('Average per week, last 4 weeks', f'{k["avg4"]:,.0f} units')
            st.write('' if k['prev4'] is None else f'4 weeks before: {k["prev4"]:,.0f} units')

    ahead = ins.ahead_weeks(last) - ins.YEAR
    bf = sorted(pm.event_labels(G.Week.unique()))
    changes = sorted(G[G.regime.diff().fillna(0).gt(0) & G.series.eq(G.series.shift())].Week.unique())
    for col, title, ylab, fmt in (('units', 'Weekly sales', 'Units', ',.0f'), ('price', 'Weekly price', '€', ',.2f')):
        f = go.Figure()
        for s, g in G.groupby('series', sort=False):
            f.add_trace(line(g.Week, g[col], s, color[s], fmt=fmt))
        if ahead[0] >= G.Week.min():
            f.add_vrect(x0=ahead[0] - pd.Timedelta(days=3), x1=ahead[-1] + pd.Timedelta(days=3), fillcolor=COLORS[0], opacity=.10, line_width=0)
            f.add_trace(go.Scatter(x=[None], y=[None], mode='markers', name='Coming 13 weeks, last year',
                                   marker=dict(symbol='square', size=11, color='rgba(37,125,224,.25)')))
        for w in bf:
            f.add_vrect(x0=w - pd.Timedelta(days=3), x1=w + pd.Timedelta(days=3), fillcolor=MUTED, opacity=.18, line_width=0)
        if bf:
            f.add_trace(go.Scatter(x=[None], y=[None], mode='markers', name='BF/Cyber Monday (possible)',
                                   marker=dict(symbol='square', size=11, color='rgba(138,138,138,.45)')))
        for w in changes:
            f.add_vline(x=w, line_dash='dot', line_color=MUTED)
        if changes:
            f.add_trace(line([None], [None], 'Price-regime change', MUTED, dash='dot'))
        chart(f, title, ylab, 360 if col == 'units' else 260)

    if K:
        st.markdown('**⚡ Peak week in the last 52 weeks**')
        table(pd.DataFrame([{'Series': s, 'Week': f'{k["peak_week"]:%d %b %Y}', 'Sales (units)': k['peak_units'],
                             'vs typical week': k['peak_vs_typical'], '🏷️ Price vs typical': k['peak_price_vs_typical']}
                            for s, k in K.items()]),
              {'Sales (units)': '{:,.0f}', 'vs typical week': '{:.1f}×', '🏷️ Price vs typical': '{:+.0%}'})
        st.write('Typical = median of the last 52 weeks. A peak at a lower price does not show that the price caused it.')

    st.subheader('Compare')
    with st.expander('Sales shares by product group'):
        t = ins.shares(D)
        f = go.Figure(go.Bar(x=[f'Product {p}' for p in t.Product], y=t['Share, history used'], marker_color=COLORS[0],
                             text=[f'{v:.1%}' for v in t['Share, history used']], textposition='outside', cliponaxis=False))
        f.update_yaxes(tickformat='.0%'); f.update_layout(hovermode='closest')
        chart(f, 'Share of units over the history the app uses', 'Share of units', 300)
        table(t, {'Units, history used': '{:,.0f}', 'Share, history used': '{:.1%}', 'Units, last 52 weeks': '{:,.0f}',
                  'Share, last 52 weeks': '{:.1%}'})
    with st.expander('Steady seller vs spiky seller'):
        V = ins.variability(D)
        if len(V) < 2:
            st.info('Not enough series with a year of history to compare.')
        else:
            names_v = list(V.Series)
            a, b = st.columns(2)
            first = a.selectbox('Steady example', names_v, key=kept('steady', names_v[0], names_v))
            second = b.selectbox('Spiky example', names_v, key=kept('spiky', names_v[-1], names_v))
            remember('steady'); remember('spiky')
            for col, s in zip(st.columns(2), (first, second)):
                r = V[V.Series == s].iloc[0]
                g = D[D.series == s].tail(52)
                with col:
                    st.markdown(f'**{s}**: variation {r.Variation:.2f}, highest week {r["Highest ÷ typical week"]:.1f}× typical')
                    f = go.Figure(line(g.Week, g.units, s, COLORS[0]))
                    chart(f, f'{s}, last 52 weeks', 'Units', 260)
            st.write('Variation = standard deviation divided by the average, last 52 weeks. Higher means less steady. The two '
                     'defaults are the lowest and highest; a series that grew strongly also scores high.')
    with st.expander('Seasonal peaks'):
        f = go.Figure()
        months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
        for s, g in G.groupby('series', sort=False):
            m = ins.month_profile(g)
            f.add_trace(line(months, m.avg, s, color[s]))
        chart(f, f'Average weekly sales by calendar month, product {product}', 'Units per week', 300)
        st.write('The history covers each month only once or twice, and includes price cuts and one-off weeks. Read this as a '
                 'pattern to check, not as proof of a season.')
    with st.expander('Regional differences'):
        t = ins.regional(D, {s: r for s, (r, _) in N.items()})
        table(t, {c: ('{:,.0f}' if c.endswith('units') else '{:.1%}') for c in t.columns if c != 'Product'})
        st.write('Share = the region\'s part of that product\'s units over the history the app uses.')
    with st.expander('Starts, stops and gaps'):
        table(ins.starts_and_gaps(L, D))
        st.write(f'A "possible stop" needs at least {ins.STOP_WEEKS} zero weeks at the end. The weekly history alone cannot confirm '
                 'a launch or a withdrawal; check with the product owner.')
    st.download_button('Download selected history (CSV)', to_csv(G[['Week', 'series', 'units', 'price']]), 'history.csv', 'text/csv', on_click='ignore')
    next_button('Next: Forecast this product →', 2)

# ------------------------------------------------------------ 3. Forecast & Decide
def read_json(name):
    try:
        return json.loads((HERE / name).read_text())
    except (OSError, ValueError):
        return {}

def fixed_methods(default):
    """The team's recorded choices apply when all their product names exist in the file; otherwise the automatic rule."""
    team = {p: m for p, m in read_json('overrides.json').items() if m in fl.METHODS}
    fits = bool(team) and set(team) <= set(default)
    return {**default, **(team if fits else {})}, (team if fits else {})

ICON = {dx.UNTESTED: '⛔', dx.CHECK: '⚠️', dx.CLEAR: '○'}
STRONG_BIAS = -0.40          # from here the bias adjustment is pointed out next to the number (judgement value)

def planner_tables(result, base, choice, picked, N):
    """The recommended tables, with the weekly rows replaced for series where the planner chose another method."""
    if not picked:
        return base
    rows = base['Forecast_52w']
    built = {}
    parts = []
    for s, part in rows.groupby('series', sort=False):
        if s in picked:
            product = N[s][1]
            run = (product, picked[s])
            if run not in built:
                built[run] = fl.build_outputs(result, {**choice, product: picked[s]})[0]['Forecast_52w']
            part = built[run][built[run].series == s]
        parts.append(part)
    return {**base, 'Forecast_52w': pd.concat(parts, ignore_index=True)}

def change_method(widget, s, recommended, picked):
    if ss[widget] == recommended:
        picked.pop(s, None)
    else:
        picked[s] = ss[widget]

def back_to_recommended(widget, s, recommended, picked):
    ss[widget] = recommended
    picked.pop(s, None)

def method_picker(key, s, product, recommended, method, picked, BT, F, life, default, n):
    stats = BT[BT.series == s].groupby('method')[['MAPE', 'bias']].mean()
    options = [m for m in fl.METHODS if m in F[s]]
    word = 'default' if product in life else 'recommended'

    def label(m):
        text = f'{"⭐ " if m == recommended else ""}{m}{f" ({word})" if m == recommended else ""}'
        if m not in stats.index:
            return text + ' · no past test'
        bias = stats.bias[m]
        return text + f' · MAPE {stats.MAPE[m]:.0%} · bias {signed(bias)} ({"too low" if bias < 0 else "too high"})'

    widget = f'method_{key}_{s}'
    if ss.get(widget) not in options:
        ss[widget] = method
    c1, c2 = st.columns([4, 1], vertical_alignment='bottom')
    c1.selectbox(f'Forecast method for {s}', options, format_func=label, key=widget,
                 on_change=change_method, args=(widget, s, recommended, picked))
    if method != recommended:
        c2.button(f'Back to {word}', on_click=back_to_recommended, args=(widget, s, recommended, picked), width='stretch')

    reason = read_json('method_reasons.json').get(product)
    if product in life:
        why = ('This product has a new price level. **No method has been validated for it**, so none can be called the best. '
               'The default is the method built for a new price level; treat every option as a judgement. '
               'The MAPE and bias shown do not measure accuracy at the new price level.')
    elif recommended != default[product]:
        why = 'Recommended by the team, a judgement and not simply the lowest error. ' + (
            reason['reason'] if reason and reason.get('method') == recommended else 'No reason is recorded.')
    else:
        why = (f'Recommended because it has the lowest average MAPE in past tests for product {product}, all regions together.'
               if len(stats) else 'No past test exists, so the 13-week moving average is the default.')
    st.write(f'⭐ **{recommended}:** {why}')
    if len(stats) and product not in life:
        best = stats.MAPE.idxmin()
        if best != recommended:
            st.write(f'For {s} alone, **{best}** has the lowest MAPE ({stats.MAPE[best]:.0%} vs {stats.MAPE[recommended]:.0%}). '
                     'A lower error on one series in past tests does not guarantee a better forecast.')
    st.write('MAPE and bias in the list are for this series, from 13-week past tests. The list applies to this series only and '
             'to every planning period.')

def restore_decisions(result, base, choice, key, N, uploader):
    """Button callback: puts the decisions of an exported log back, only where the total can be reproduced."""
    file = ss.get(uploader)
    if file is None:
        ss['restore_result'] = ('error', 'Choose a decision log file first.')
        return
    F, fut = result[3], result[5]
    try:
        log = dx.read_log(file.getvalue())
        n, entries, totals, problems = dx.entries_from_log(log, fut[0], {s: set(F[s]) for s in F})
    except ValueError as e:
        ss['restore_result'] = ('error', str(e))
        return
    picked = {s: d['method'] for s, d in entries.items() if d['method'] != choice[N[s][1]]}
    methods = {**ss.get(f'methods_{key}', {})}
    for s in entries:
        methods.pop(s, None)
    methods.update(picked)
    tables = planner_tables(result, base, choice, methods, N)
    E = dx.evidence(result, tables, choice, n, methods)
    check = dx.meeting_plan(tables, E, entries, n)[1].set_index('Series')
    good = {}
    for s, d in entries.items():
        value = check.at[s, 'Decided total']
        if pd.isna(value) or int(value) != totals[s]:
            problems.append(f'{s}: the file says {totals[s]:,} units, but this data gives '
                            f'{"no valid decision" if pd.isna(value) else f"{int(value):,}"}. Check it and save it again.')
        else:
            good[s] = d
    final = ss.setdefault(f'methods_{key}', {})
    for s, d in good.items():
        if s in picked:
            final[s] = picked[s]
        else:
            final.pop(s, None)
        ss.setdefault(f'decisions_{key}_{n}', {})[s] = d
        for stale in (f'method_{key}_{s}', f'basis_{key}_{n}_{s}', f'own_{key}_{n}_{s}', f'note_{key}_{n}_{s}'):
            ss.pop(stale, None)                       # the widgets read the restored values again
    ss['period'] = ss['keep_period'] = n
    same_file = 'Data file id' not in log or log['Data file id'].iloc[0] == key
    text = f'Restored **{len(good)} decision(s)** for the {n}-week plan.'
    if not same_file:
        text += ' The log was made with a different version of the data file: check the restored numbers.'
    if problems:
        text += '\n\nNot restored:\n' + '\n'.join(f'- {p}' for p in problems)
    ss['restore_result'] = ('warning' if problems or not same_file else 'success', text)

def restore_panel(result, base, choice, key, N):
    done = ss.get('restore_result')
    with st.expander('↩️ Continue earlier work: restore saved decisions', expanded=bool(done)):
        st.write('Closed or reloaded the page? Upload the same sales file in the left panel, then upload the **Decision log (CSV)** '
                 'you downloaded before. Restored decisions replace saved ones for the same series.')
        uploader = f'restore_file_{key}'
        st.file_uploader('Decision log (CSV)', type=['csv'], key=uploader)
        st.button('Restore decisions', on_click=restore_decisions, args=(result, base, choice, key, N, uploader))
        if done:
            {'success': st.success, 'warning': st.warning, 'error': st.error}[done[0]](done[1])

def number_box(label, name, default, low, high, where=st):
    """A typed whole number with a fixed range. An invalid entry is reported and the last valid value stays in use."""
    key = kept('text_' + name, str(default))
    text = where.text_input(label, key=key)
    remember(key)
    valid = text.strip().isdigit() and low <= int(text.strip()) <= high
    if valid:
        ss['value_' + name] = int(text.strip())
    value = ss.get('value_' + name, default)
    if not valid:
        where.error(f'Enter a whole number from {low} to {high}. Using {value} for now.')
    return value

def select_series(s):
    ss['series'] = s
    ss['keep_series'] = s

def next_series(s):
    select_series(s)
    ss['scroll'] = ss.get('scroll_count', 0) + 1
    ss['scroll_count'] = ss['scroll']

def save_decision(store, s, ids, method, own_method):
    own = ss.get(ids['own'])
    basis = dx.MY_OWN if ss[ids['basis']] == 'Enter my own number' else dx.SUGGESTED
    note = ss.get(ids['note'], '')
    problem = dx.check_own(own, note) if basis == dx.MY_OWN else (
        'give a reason for not using the recommended method' if own_method and not note.strip() else None)
    if problem:
        ss['problem'] = (s, problem)
    else:
        ss.pop('problem', None)
        ss[store][s] = {'basis': basis, 'own': own, 'note': note, 'method': method}

def remove_decision(store, s):
    ss[store].pop(s, None)

def page_forecast(data, key):
    L, D0 = load(data)[2], load(data)[3]
    st.header('Forecast & Decide')
    if not review(data, key):
        st.info('The forecast starts after you confirm the points above. If they are mistakes, correct the file and upload it again.')
        return
    with st.spinner('Preparing forecasts. The first time for each file this can take a few minutes…'):
        try:
            result = engine(data)
        except ValueError as e:
            st.error(str(e)); return
    D, BT, default, F, info, fut, idx, life, order, origins = result
    N = names(D0)
    choice, team = fixed_methods(default)
    base, meta = fl.build_outputs(result, choice)      # recommended methods: this also makes the submission file

    n = st.radio('Planning period (applies to the whole plan)', [4, 8, 13], horizontal=True, key=kept('period', 13, [4, 8, 13]),
                 format_func=lambda v: f'Next {v} weeks')
    remember('period')
    weeks = pd.DatetimeIndex(fut[:n])
    restore_panel(result, base, choice, key, N)
    st.write(f'Week dates **{weeks[0]:%d %b %Y}** to **{weeks[-1]:%d %b %Y}**.')
    picked_methods = ss.setdefault(f'methods_{key}', {})     # {series: method}, only where it is not the recommended one
    tables = planner_tables(result, base, choice, picked_methods, N)
    E = dx.evidence(result, tables, choice, n, picked_methods)
    recommended_E = dx.evidence(result, base, choice, n).set_index('Series')
    store = f'decisions_{key}_{n}'
    stored = ss.setdefault(store, {})
    used = dict(zip(E.Series, E.Method))
    saved = {x: d for x, d in stored.items() if d['method'] == used.get(x)}   # saved with the method selected now
    skipped = [s for s in order if s not in F]
    if skipped:
        st.warning('No forecast (not enough usable history): ' + ', '.join(skipped))
    low = int((E.Bias <= dx.LOW_BIAS).sum())
    if low:
        who = f'all {len(E)} series' if low == len(E) else f'{low} of {len(E)} series'
        st.warning(f'**Forecasts have often been too low.** When tested on past sales, the 13-week forecast for **{who}** '
                   f'was on average at least {abs(dx.LOW_BIAS):.0%} below what was really sold.\n\n'
                   '**What to do:**\n'
                   '1. The suggested number is already raised to correct this where possible. This correction has not been tested, '
                   'so treat it as an estimate.\n'
                   '2. Before you save, compare each number with recent sales and the same weeks last year.\n'
                   f'3. "{dx.CLEAR}" only means no extra problem was found. It does not mean the number is right.')

    # ---- needs attention
    st.subheader('1. Needs attention')
    A = pd.DataFrame({'Series': E.Series, 'Status': [f'{ICON[v]} {v}' for v in E.Status], 'Why': E.Why,
                      'Method': [m if own else f'⭐ {m}' for m, own in zip(E.Method, E['Own method'])],
                      'Suggested units': E['Proposed total'],
                      'Your decision': ['✓ Reviewed' if s in saved else ('Method changed: save again' if s in stored else 'Not reviewed')
                                        for s in E.Series]})
    picked = st.dataframe(A.style.format({'Suggested units': '{:,.0f}'}), hide_index=True, width='stretch', height='content',
                          on_select='rerun', selection_mode='single-row', key=f'attention_{key}_{n}',
                          column_config={'Why': st.column_config.TextColumn(width='large')})
    rows = picked.selection.rows
    clicked = A.Series.iloc[rows[0]] if rows else None
    if clicked and clicked != ss.get(f'clicked_{n}'):
        select_series(clicked)
    ss[f'clicked_{n}'] = clicked

    options = [s for s in order if s in F]
    start = ss.get('keep_series') if ss.get('keep_series') in options else E.Series.iloc[0]
    s = st.selectbox('Series (or click a row above)', options, key=kept('series', start, options))
    remember('series')
    r = E[E.Series == s].iloc[0]
    region, product = N[s]
    ss['keep_product'] = product                      # Explore follows the series chosen here, and the reverse
    if region not in ss.get('keep_regions', [region]):
        ss['keep_regions'] = ss['keep_regions'] + [region]
    recommended = choice[product]
    method = used[s]
    g = D[D.series == s]
    t52 = tables['Forecast_52w'].query('series == @s')

    # ---- forecast
    st.subheader(f'2. {s}: forecast for the next {n} weeks', anchor='forecast')
    jump = ss.pop('scroll', None)
    method_picker(key, s, product, recommended, method, picked_methods, BT, F, life, default, n)
    own_method = method != recommended
    a, b, c = st.columns(3)
    with a.container(border=True):
        st.metric(f'Demand with {method}' if own_method else 'Suggested demand', f'{r["Proposed total"]:,.0f} units')
        st.write('Planning figure (bias-adjusted)' if r.Suggested == dx.PLANNING else 'Forecast (no bias-adjusted figure exists)')
        if own_method:
            other = recommended_E.loc[s, 'Proposed total']
            gap = f' ({signed(r["Proposed total"] / other - 1)} for your choice)' if other > 0 else ''
            st.write(f'{"Default" if product in life else "⭐ Recommended"} method gives **{other:,.0f} units**{gap}.')
    with b.container(border=True):
        st.metric(f'Actual, last {n} weeks', f'{r["Recent total"]:,.0f} units')
        if pd.notna(r.Change):
            st.write(f'Forecast number is {signed(r.Change)} vs this')
    with c.container(border=True):
        ly = ins._window(g, weeks - ins.YEAR)
        st.metric('Same weeks last year', '–' if ly is None else f'{ly:,.0f} units')
        if ly:
            st.write('⚠️ Low base' if ly < ins.LOW_BASE * r['Proposed total'] else f'Forecast number is {signed(r["Proposed total"] / ly - 1)} vs this')
    message = f'**{ICON[r.Status]} {r.Status}**' + (f': {r.Why}.' if r.Why else '.') + f'\n\n**What to do:** {dx.suggestion_text(r)}'
    {dx.UNTESTED: st.error, dx.CHECK: st.warning, dx.CLEAR: st.info}[r.Status](message)
    if pd.notna(r['Product bias']) and r['Product bias'] <= STRONG_BIAS:
        st.warning(f'**Large bias adjustment (×{r["Adjust factor"]:.1f}).** In past tests {method} forecast product {product} '
                   f'{abs(r["Product bias"]):.0%} too low (all regions). The forecast of {r["Forecast total"]:,.0f} units is raised to '
                   f'{r["Planning total"]:,.0f}. Look at both numbers before deciding.')
    if n < 13:
        st.write('Past tests measured 13-week forecasts, so no error range is shown for this shorter period. The warnings '
                 f'compare with the last {n} weeks.')

    f = go.Figure()
    f.add_trace(line(g.Week, g.units, 'Actual', INK))
    w52 = pd.to_datetime(t52.Week)
    planned = t52.forecast_planning.iloc[:13]
    if r.Suggested == dx.PLANNING:
        f.add_trace(line(w52[:13], planned.astype(float), 'Planning figure (suggested), weeks 1–13', COLORS[0], 3))
        f.add_trace(line(w52[:13], t52.forecast_mape[:13], 'Forecast before adjustment', COLORS[1], dash='dash'))
    else:
        f.add_trace(line(w52[:13], t52.forecast_mape[:13], 'Forecast (suggested), weeks 1–13', COLORS[0], 3))
    f.add_trace(line(w52[12:], t52.forecast_mape[12:], 'Weeks 14–52 (indicative only)', MUTED, dash='dot'))
    if own_method:
        t_rec = base['Forecast_52w'].query('series == @s').head(13)
        column = 'forecast_planning' if recommended_E.loc[s, 'Suggested'] == dx.PLANNING else 'forecast_mape'
        f.add_trace(line(w52[:13], t_rec[column].astype(float), f'Recommended: {recommended}, weeks 1–13', COLORS[2], 2, 'dashdot'))
    f.add_vrect(x0=weeks[0] - pd.Timedelta(days=3), x1=weeks[-1] + pd.Timedelta(days=3), fillcolor=COLORS[0], opacity=.08, line_width=0)
    chart(f, f'{s}, {method}: history and next 52 weeks (shaded: your period)', 'Units', 420)
    if t52.level_warning.iloc[0]:
        st.warning(f'Long view: {t52.level_warning.iloc[0]}. Do not use weeks 14–52 without checking.')
    with st.expander('Week by week'):
        shown = planned.head(n) if r.Suggested == dx.PLANNING else t52.forecast_mape.head(n)
        w = pd.DataFrame({'Week': t52.Week.head(n).to_numpy(), 'Units with the selected method': shown.astype(int).to_numpy(),
                          'Forecast in submission file': base['Forecast_52w'].query('series == @s').forecast_mape.head(n).to_numpy()})
        table(w)

    with st.expander('Why this method, and which future price is assumed'):
        why_this_method(BT, info, D, s, product, recommended, default, team, life, method)
    if st.toggle('How reliable is this? Method comparison and past forecasts', key=kept('reliable', False)):
        reliability(data, result, {**choice, product: method}, s, product, r)
    remember('reliable')

    price_cut_section(data, key, s, region, product)

    # ---- decide
    st.subheader(f'4. Decide: {s}, next {n} weeks')
    current = stored.get(s)
    if current and s not in saved:
        st.warning(f'Your saved decision used **{current["method"]}**. It is not counted while another method is selected. '
                   'Switch back, or save again.')
    ids = {k: f'{k}_{key}_{n}_{s}' for k in ('basis', 'own', 'note')}
    if ids['basis'] not in ss:
        ss[ids['basis']] = 'Enter my own number' if current and current['basis'] == dx.MY_OWN else 'Use suggested'
    if r.Status != dx.CLEAR:
        st.markdown(f'{ICON[r.Status]} **{r.Status}**: {r.Why}. Choosing a number does not validate it.')
    mode = st.radio(f'{method}: {r["Proposed total"]:,.0f} units' + ('' if own_method else ' (suggested)'),
                    ['Use suggested', 'Enter my own number'], horizontal=True, key=ids['basis'],
                    format_func=lambda v: 'Use this forecast number' if v == 'Use suggested' else v)
    if own_method and mode == 'Use suggested':
        if ids['note'] not in ss:
            ss[ids['note']] = current['note'] if current else ''
        st.text_input('Reason for not using the recommended method (required)', key=ids['note'])
    if mode == 'Enter my own number':
        if ids['own'] not in ss:
            ss[ids['own']] = int(current['own']) if current and current.get('own') is not None else None
        if ids['note'] not in ss:
            ss[ids['note']] = current['note'] if current else ''
        c1, c2 = st.columns([1, 3])
        c1.number_input(f'My total for {n} weeks (units)', min_value=0, step=1, key=ids['own'])
        c2.text_input('Reason (required)', key=ids['note'])
    c1, c2, c3 = st.columns([1, 1, 3])
    c1.button('Save decision', type='primary', on_click=save_decision, args=(store, s, ids, method, own_method), width='stretch')
    if current:
        c2.button('Remove decision', on_click=remove_decision, args=(store, s), width='stretch')
    todo = [x for x in E.Series if x not in saved and x != s]
    if todo:
        c3.button(f'Next series not reviewed: {todo[0]} →', on_click=next_series, args=(todo[0],))
    if ss.get('problem', ('', ''))[0] == s:
        st.error(f'Not saved: {ss["problem"][1]}.')
    weekly, log, invalid = dx.meeting_plan(tables, E, saved, n)
    if s in saved:
        row = log[log.Series == s].iloc[0]
        st.success(f'Saved: **{row["Decided total"]:,} units** ({row.Basis}).')
        unsaved = (mode == 'Enter my own number') != (saved[s]['basis'] == dx.MY_OWN) or (
            mode == 'Enter my own number' and (ss.get(ids['own']) != saved[s]['own'] or ss.get(ids['note']) != saved[s]['note'])) or (
            own_method and ss.get(ids['note'], saved[s]['note']) != saved[s]['note'])
        if unsaved:
            st.warning('You changed something after saving. Press **Save decision** to keep the change.')
    else:
        st.info('Not reviewed yet. It is not part of the meeting total until you save a decision.')

    meeting_summary(weekly, log, invalid, n, weeks, E, data, D, BT, tables, choice, order)

    with st.expander('Submission forecast file (13 weeks) and technical downloads'):
        st.write('This file holds the forecast before the bias adjustment. Your decisions do not change it.')
        st.write('It always uses the recommended methods, also if you selected another method above.')
        table(base['Demand_Forecast_13w'])
        st.write('Methods: ' + '; '.join(f'product {p} = {m}' for p, m in sorted(meta['used'].items())))
        for col, (name, label) in zip(st.columns(3), (('Demand_Forecast_13w', '13-week forecast (CSV)'),
                ('Forecast_52w', '52-week view (CSV)'), ('Backtest_Summary', 'Accuracy summary (CSV)'))):
            col.download_button(label, to_csv(base[name]), name + '.csv', 'text/csv', width='stretch', on_click='ignore')
    if jump:                                          # after "Next series": show the new forecast, not the old decision area
        st.html(f"<script>/* {jump} */ setTimeout(() => document.getElementById('forecast')?.scrollIntoView(), 400)</script>",
                unsafe_allow_javascript=True)

def why_this_method(BT, info, D, s, product, method, default, team, life, selected):
    """method = the recommended one for the product; selected = the one the planner uses for this series."""
    pool = BT[BT['product'] == product]
    st.markdown(f'**{"Default" if product in life else "Recommended"} method for product {product}: {method}**')
    reason = read_json('method_reasons.json').get(product)
    if method != default[product]:
        if reason and reason.get('method') == method:
            st.write(f'Team judgement recorded for the submitted data set. {reason["reason"]}')
        else:
            st.write('Chosen by the team instead of the automatic rule. No reason is recorded.')
        compare = []
        for m, label in ((method, 'Team choice'), (default[product], 'Automatic pick')):
            x = pool[pool.method == m]
            latest, season = x[x.origin == BT.origin.max()], x[x.origin == BT.origin.min()]
            compare.append({'': label, 'Method': m, 'MAPE, all test dates': x.MAPE.mean(), 'MAPE, latest test': latest.MAPE.mean(),
                            'MAPE, earliest test': season.MAPE.mean()})
        wide_table(pd.DataFrame(compare), {c: '{:.1%}' for c in ('MAPE, all test dates', 'MAPE, latest test', 'MAPE, earliest test')})
        st.write('The team choice was made using these same test dates, so its errors are likely optimistic.')
    elif product in life:
        st.write('This product had a lasting price change, so the app uses the method built for a new price level. The past '
                 'tests cannot show how accurate it is now.')
    else:
        x = pool[pool.method == method]
        if len(x):
            st.write(f'Automatic rule: lowest average error (MAPE) over {pool.origin.nunique()} past test dates, with all regions of '
                     f'the product together ({x.MAPE.mean():.1%}). The method for new price levels is not considered here.')
        else:
            st.write('No past test exists for this product, so the app uses the 13-week moving average.')
    st.markdown('**Future price**')
    rel = info[s]['future_rel_price']
    g = D[D.series == s]
    cur = g[g.regime == g.regime.iloc[-1]]
    regular = cur.mprice.tail(13).quantile(.75)
    if selected != method:
        st.write(f'You selected **{selected}** for {s}. The price information below is for your selection.')
    method = selected
    if method in PRICE_METHODS:
        st.write(f'Every future week: **{rel:.1%} of the regular price** (about €{rel * regular:.2f}, if the regular price stays near '
                 f'€{regular:.2f}). This is the average of the last 26 weeks, including price cuts. No planned price cut is built in.'
                 + (' In the combination, two of the four methods use this price.' if method == 'Combination' else ''))
        if info[s]['price_elasticity'] > 0:
            st.warning('For this series, the price fit shows more sales at higher prices. That is unlikely to be a real price '
                       'effect, so be careful with the price-based part of the forecast.')
    else:
        st.write(f'**{method} does not use a future price.** Price-based methods in the comparison assume {rel:.1%} of the regular '
                 'price, the average of the last 26 weeks including price cuts.')

def reliability(data, result, choice, s, product, r):
    D, BT, default, F, info, fut, idx, life, order, origins = result
    with st.container(border=True):
        st.write(f'{BT.origin.nunique()} past test dates from {BT.origin.min()} to {BT.origin.max()}. Each forecast up to 13 weeks '
                 'using only earlier data. **MAPE**: average size of the error (lower is better). **Bias**: forecast total vs '
                 'actual total (**negative = too low, positive = too high**).')
        if product in life:
            st.error('This product changed its price level. ' + (
                'No past test date came late enough to see the change, so these figures do **not** show how accurate the '
                'forecast is now.' if not BT[BT['product'] == product].lifecycle_at_origin.any() else
                'Only some past test dates saw the change.'))
        if pd.notna(r.Low):
            st.write(f'Applying the past 13-week errors to the unadjusted forecast of {r["Forecast total"]:,.0f} units gives actual '
                     f'demand between {r.Low:,.0f} and {r.High:,.0f} units. The test periods overlap; this is not a probability range.')
        g = BT[BT.series == s]
        t = g.groupby('method').agg(**{'MAPE, all dates': ('MAPE', 'mean'), 'Bias, all dates': ('bias', 'mean')})
        for label, day in (('latest test', BT.origin.max()), ('earliest test', BT.origin.min())):
            part = g[g.origin == day].set_index('method')
            t[f'MAPE, {label}'], t[f'Bias, {label}'] = part.MAPE, part.bias
        t = t.reindex([m for m in fl.METHODS if m in t.index]).reset_index().rename(columns={'method': 'Method'})
        t.insert(1, 'Used', np.where(t.Method == choice[product], '✔', ''))
        st.markdown(f'**All methods for {s}** (same test dates for every method)')
        table(t, {c: '{:.1%}' for c in t.columns[2:]})

        st.markdown('**Past forecasts vs actual sales**')
        avail = sorted(BT[BT.series == s].origin.unique(), reverse=True)
        if not avail:
            st.info('This series has no past test.')
        else:
            c1, c2 = st.columns([1, 2])
            day = c1.selectbox('Forecast made just before', avail, key=f'past_origin_{s}')
            methods = c2.multiselect('Methods (up to 3)', fl.METHODS, default=[choice[product]], max_selections=3, key=f'past_m_{s}')
            tw, fc = forecast_at(data, day, s)
            actual = D[(D.series == s) & (D.Week <= tw[-1])].tail(52)
            f = go.Figure([line(actual.Week, actual.units, 'Actual', INK)])
            for i, m in enumerate(methods):
                f.add_trace(line(tw, fc[m], m, COLORS[i]))
            f.add_vline(x=tw[0] - pd.Timedelta(days=3), line_dash='dot', line_color=MUTED)
            chart(f, f'{s}: forecast made before {day}', 'Units', 360)
            part = BT[(BT.series == s) & (BT.origin == day) & BT.method.isin(methods)][['method', 'MAPE', 'bias']]
            table(part.rename(columns={'method': 'Method', 'bias': 'Bias'}), {'MAPE': '{:.1%}', 'Bias': '{:+.1%}'})

        st.markdown('**All series by method**')
        measure = st.radio('Measure', ['MAPE', 'bias'], horizontal=True, format_func=lambda v: 'MAPE' if v == 'MAPE' else 'Bias', key='grid_measure')
        piv = BT.pivot_table(index='series', columns='method', values=measure)
        piv = piv.reindex(index=[x for x in order if x in piv.index], columns=[m for m in fl.METHODS if m in piv.columns])
        short = {'Moving average (13w)': 'Mov. avg', 'Holt (trend)': 'Holt (trend)', 'Holt-Winters (seasonal)': 'Holt-Winters',
                 'Regression (price)': 'Regression', 'ARIMAX (price)': 'ARIMAX', 'Combination': 'Combined',
                 'Robust seasonal level': 'Robust seas.', 'Phase-weighted level': 'Phase-wtd'}
        st.dataframe(piv.rename(columns=short).rename_axis('Series').style.format('{:.0%}', na_rep='–'), width='stretch', height='content')

def price_cut_section(data, key, s, region, product):
    st.subheader('3. 🏷️ Planning a price cut?')
    goal = st.radio('My goal', ['profit', 'revenue'], horizontal=True, key=kept('goal', 'profit', ['profit', 'revenue']),
                    format_func=lambda v: 'Protect profit' if v == 'profit' else 'Grow revenue')
    remember('goal')
    c1, c2 = st.columns(2)
    disc = number_box('Count as a discount from (% below regular price)', 'discount', 20, 5, 50, c1)
    with c2.expander('Finance assumption'):
        margin = number_box('Gross margin at the regular price (%), from Finance. The file has no cost data.', 'margin', 40, 1, 99, st)
    with st.spinner('Analysing price cuts…'):
        T = pm.with_margin(promo(data, disc / 100), margin / 100)
    E = T[T.evaluable].copy()
    if E.empty:
        st.info('No discounted week can be evaluated with this setting.'); return
    E['Depth'] = dx.depth_bins(E)
    N = names(load(data)[3])
    regions = list(dict.fromkeys(rg for rg, p in N.values() if p == product))
    regions.sort(key=lambda x: x != region)
    for i in range(0, len(regions), 3):
        for col, rg in zip(st.columns(max(2, len(regions[i:i + 3]))), regions[i:i + 3]):
            kind, headline, detail = dx.price_action(E[(E['product'] == product) & (E.region == rg)], goal)
            with col.container(border=True):
                st.markdown(f'**{rg} {product}**' + (' (the series you are deciding)' if rg == region else ''))
                text = {'test': '🧪 ', 'no': '⛔ ', 'data': '❔ '}[kind] + f'**{headline}**'
                {'test': st.success, 'no': st.error, 'data': st.warning}[kind](text)
                st.write(detail)
    st.markdown(f'⚠️ **This forecast does not include your planned discount.** If you adjust the number, enter your reason. '
                f'Based on past weeks without a controlled test; profit assumes a **{margin}% margin**.')
    if st.toggle('See the evidence', key=kept('evidence', False)):
        price_evidence(T, E, product, disc / 100, margin / 100, goal)
    remember('evidence')

def price_evidence(T, E, product, disc, margin, goal):
    with st.container(border=True):
        m = f'{margin:.0%}'
        st.markdown(f'**All products:** of {len(E)} comparable discount weeks (counted by series), **{int((E.revenue_delta > 0).sum())} '
                    f'beat revenue break-even** and **{int((E.gp_delta > 0).sum())} beat profit break-even** at a {m} margin. Estimated '
                    f'difference: revenue **{euro(E.revenue_delta.sum())}**, gross profit **{euro(E.gp_delta.sum())}** ({m} margin).')
        f = go.Figure()
        for name, mask, color, symbol in (('Beat revenue break-even', E.revenue_delta > 0, COLORS[0], 'circle'),
                                          ('Missed revenue break-even', E.revenue_delta <= 0, COLORS[1], 'diamond')):
            e = E[mask]
            f.add_trace(go.Scatter(x=e.discount, y=e.uplift, mode='markers', name=name,
                        marker=dict(color=color, symbol=symbol, size=8, line=dict(color='#12161c' if DARK else 'white', width=1)),
                        customdata=np.stack([e.series, e.Week.dt.strftime('%d %b %Y')], axis=1) if len(e) else None,
                        hovertemplate='%{customdata[0]}, %{customdata[1]}<br>discount %{x:.0%}, sales %{y:.2f}x expected<extra></extra>'))
        x = np.linspace(disc, max(E.discount.max(), disc + .05), 200)
        f.add_trace(line(x, 1 / (1 - x), 'Revenue break-even (above = beat)', INK, fmt='.2f'))
        xg = x[x < margin - .02]
        if len(xg):
            f.add_trace(line(xg, margin / (margin - xg), f'Profit break-even, {m} margin (above = beat)', INK, dash='dash', fmt='.2f'))
        f.update_xaxes(title='Discount', tickformat='.0%')
        f.update_yaxes(type='log', tickvals=[.1, .25, .5, 1, 2, 4, 8, 16], ticktext=['0.1x', '0.25x', '0.5x', '1x', '2x', '4x', '8x', '16x'])
        f.update_layout(hovermode='closest')
        chart(f, 'Sales needed and achieved, all products (actual ÷ expected, log scale)', 'Actual ÷ expected', 420)

        st.markdown(f'**Does the pattern repeat in the other region? Product {product}:** {dx.same_pattern(E, product)}')
        R = dx.region_comparison(E)
        R = R[R['Product'] == product].drop(columns='Product')
        wide_table(R, {c: '{:+,.0f}' if c == 'Extra units' else '{:,.0f}' for c in ('Expected units', 'Actual units', 'Extra units', 'Extra units needed to keep revenue')})
        st.write('Sums over the comparable discount weeks. Extra units = actual minus expected. Large weeks can lift '
                 'a total even when most cases miss break-even, so read the case counts too.')

        st.markdown(f'**Season or product mix?** Weeks in which product {product} was discounted')
        mix = dx.product_mix(T, product)
        if mix.empty:
            st.write('No comparable weeks.')
        else:
            wide_table(mix, {'This product, actual ÷ expected (median)': '{:.2f}x', 'Other products at regular price, same weeks (median)': '{:.2f}x',
                        'Share of region units, discount weeks': '{:.0%}', 'Share of region units, other weeks': '{:.0%}'})
            st.write('If other products at regular price also sold above expected, something shared such as a season or holiday may '
                     'explain part of the uplift. A higher share in discount weeks can mean sales moved between products. '
                     'Neither shows a cause.')
        st.write(f'**Rules for the action cards:** at least {dx.MIN_CASES} cases at a depth. "Test" = more than half beat the '
                 f'break-even for your goal; the depth with the highest share is shown, which is not necessarily the one earning the most. '
                 f'"Weak evidence" = fewer than {dx.WEAK_SHARE:.0%} of cases.')
        with st.expander('Method and assumptions'):
            st.markdown(f"""
**How this is estimated**
- **Regular price:** the higher-end price (75th percentile) of the previous 13 weeks. Needs 6 prices.
- **Expected sales:** typical sales in nearby regular-price weeks, adjusted for the month.
- **Discount:** price at least {disc:.0%} below the regular price.
- **Profit:** assumes {m} margin at regular price and the same unit cost during the discount. At discounts of {m} or more, extra sales cannot reach profit break-even.
- **Missing prices:** a week without a price is not classified and is skipped.

**Keep in mind**
- These are estimates, not proof that the discount caused the change.
- Holiday-week discounts are included in results.
- The estimate uses later weeks, so it is not a forecast.
- It does not measure stock-outs, early buying or sales taken from other products.""")
        with st.expander('Technical details'):
            st.markdown("""
- Regular price uses the same series and the same price level (lasting changes of more than 50% start a new level; detecting a change looks 8 weeks ahead).
- Expected sales = median units of other regular-price weeks within ±8 weeks (±13 if fewer than 3; no estimate if still fewer), same series and price level, multiplied by a month factor.
- Month factor = average ratio of actual to nearby sales in other regular-price weeks of the same calendar month, same series and price level, any year. Ratios are limited to 1/3 to 3; the factor is 1 if there are fewer than 3.
- Weeks that may contain Black Friday or Cyber Monday are left out of expected sales and the month factor.
- A final week whose price is more than 50% from the 75th percentile of the 8 weeks before is left out of expected sales and of the results.
- Break-even sales compared with expected: revenue 1/(1−d); gross profit m/(m−d), with discount d and margin m.""")
        st.download_button('Download price-cut table (CSV)', to_csv(T), 'price_cuts.csv', 'text/csv', on_click='ignore')

def meeting_summary(weekly, log, invalid, n, weeks, E, data, D, BT, tables, choice, order):
    st.divider()
    st.subheader('Meeting summary')
    done, todo = log[log.Reviewed == 'Reviewed'], log[log.Reviewed != 'Reviewed']
    c = st.columns(3)
    c[0].metric('Series reviewed', f'{len(done)} of {len(log)}')
    c[1].metric(f'Decided total, {n} weeks', f'{int(done["Decided total"].sum()):,} units')
    c[2].metric('Not reviewed (suggested only)', f'{int(todo["Suggested total"].sum()):,} units')
    if invalid:
        st.error('Fix these decisions:\n\n' + '\n'.join(f'- {i}' for i in invalid))
    if len(done):
        st.markdown('**Decided**')
        wide_table(done[['Series', 'Decided total', 'Method', 'Basis', 'Reason / note', 'Status', 'Warnings']], {'Decided total': '{:,.0f}'})
    if len(todo):
        st.markdown('**Not reviewed** (not part of the decided total)')
        wide_table(todo[['Series', 'Suggested total', 'Status', 'Warnings']], {'Suggested total': '{:,.0f}'})
    st.markdown('#### 📄 Export report')
    st.write('One file with the summary, your decisions, sales history, forecast by series, accuracy and past price cuts, '
             'with charts. Open it in a browser; use **Print or save as PDF** at the top.')
    discount, margin = ss.get('value_discount', 20) / 100, ss.get('value_margin', 40) / 100
    cuts = pm.with_margin(promo(data, discount), margin)
    parts = dict(D=D, BT=BT, tables=tables, E=E, log=log, choice=choice, order=order, weeks=weeks, discounts=cuts,
                 discount=discount, margin=margin, today=pd.Timestamp.now())
    st.download_button('📄 Export report with charts', lambda: report.build(**parts).encode(), f'demand_report_{n}w.html', 'text/html',
                       type='primary', disabled=bool(invalid), on_click='ignore')
    if not len(done):
        st.write('No decision is saved yet: the report will show every series as not reviewed.')
    off = bool(invalid) or not len(done)
    log = log.assign(**{'Planning weeks': n, 'First week': f'{weeks[0]:%Y-%m-%d}', 'Data file id': hashlib.md5(data).hexdigest()[:10]})
    a, b = st.columns(2)
    a.download_button('Weekly plan of reviewed series (CSV)', to_csv(weekly), f'meeting_plan_weekly_{n}w.csv', 'text/csv', disabled=off, width='stretch', on_click='ignore')
    b.download_button('Decision log with reasons (CSV)', to_csv(log), f'decision_log_{n}w.csv', 'text/csv', disabled=off, width='stretch', on_click='ignore')
    st.write('Decisions are kept separately for each period and only while this browser session is open. **Before you close or '
             'reload the page, download the Decision log (CSV)**, one for each period you used. You can upload it again under '
             '"Continue earlier work" at the top of this step. These are demand figures, not order quantities.')

# ------------------------------------------------------------ navigation
ss.setdefault('step', 0)
ss.setdefault('visited', set())
with st.sidebar:
    st.title('Demand Planning')
    up = st.file_uploader('Weekly sales and price file', type=['xls', 'xlsx'],
                          help='Sheet 1: unit sales. Sheet 2: prices. Columns: Week, then one column per series named "Region Product".')

data = up.getvalue() if up is not None else None
key, file_error = None, None
if data is not None:
    try:
        if load(data)[3].empty:
            raise ValueError('- No series has four consecutive weeks with sales and a price.')
        key = hashlib.md5(data).hexdigest()[:10]
    except ValueError as e:
        file_error = f'**This file cannot be used yet.** Correct it and upload it again.\n\n{e}'
    except Exception as e:
        file_error = f'**This file cannot be used.** Compare it with the example file. Technical detail: {type(e).__name__}'
if ss.get('file') != key:                 # a new or removed file starts again at step 1
    ss['file'], ss['visited'], ss['step'] = key, set(), 0
    ss.pop('problem', None)
    ss.pop('restore_result', None)
if key:
    ss['visited'].add(ss['step'])

with st.sidebar:
    for i, (name, about) in enumerate(STEPS):
        active = bool(key) and ss['step'] == i
        mark = '●' if active else ('✓' if i in ss['visited'] else '○')
        st.button(f'{mark}  {i + 1}. {name}', key=f'nav_{i}', on_click=goto, args=(i,), width='stretch',
                  type='primary' if active else 'secondary', disabled=not key)
        bar = themes.THEMES[ss.get('theme', 'Light')]['accent'] if i in ss['visited'] else '#c4c4c4'
        st.markdown(f'<div style="border-left:3px solid {bar if i < len(STEPS) - 1 else "transparent"};margin-left:14px;'
                    f'padding:0 0 10px 14px;font-size:0.86rem;opacity:.75">{about}</div>', unsafe_allow_html=True)

with st.sidebar:
    st.divider()
    saved_theme = st.query_params.get('theme', 'Light')
    if 'theme' not in ss:
        ss['theme'] = saved_theme if saved_theme in themes.THEMES else 'Light'
    st.selectbox('🎨 Background colour', list(themes.THEMES), key='theme',
                 format_func=lambda v: {'Light': 'Light mode', 'Night': 'Night mode'}.get(v, v))
st.query_params['theme'] = ss['theme']
DARK, ACCENT = themes.THEMES[ss['theme']]['dark'], themes.THEMES[ss['theme']]['accent']
if DARK:
    INK = '#e8eaed'
if themes.css(ss['theme']):
    st.html(themes.css(ss['theme']))

if key is None:
    if file_error:
        st.error(file_error)
    st.header('Start by importing your data')
    st.markdown("""Upload the weekly sales and price workbook in the left panel.

- **Two sheets**, in this order: unit sales, then prices.
- Row 1 holds the headers: **Week**, then one column per series named **Region Product**, for example "North 1".
- **One row per week**, 7 days apart. Real Excel dates, numbers without currency signs, no total or comment columns.
- Leave future weeks **blank**, not 0.
- Forecasting needs at least 39 weeks of history.""")
    st.download_button('Download an example file (invented values)', dc.template(), 'example_input.xlsx', on_click='ignore')
    st.stop()

if ss['step'] == 0:
    page_data(data, key)
else:
    if not confirmed(data, key):
        st.warning('This file has unconfirmed warnings (see step 1. Data). The figures on this page may be wrong.')
    if ss['step'] == 1:
        page_explore(data)
    else:
        page_forecast(data, key)
