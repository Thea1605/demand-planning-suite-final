"""Builds the exportable report: one HTML file with interactive charts that can be printed or saved as PDF."""
import html
import numpy as np, pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs
import decisions as dx, insights as ins, promotions as pm

COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17']
INK, MUTED = '#191919', '#8a8a8a'
WIDTH = 700                                              # fits an A4 portrait page when printed
STRONG_BIAS = -0.40
e = html.escape

def _line(x, y, name, color, dash=None, width=2, fmt=',.0f'):
    return go.Scatter(x=x, y=y, name=name, mode='lines', line=dict(color=color, width=width, dash=dash),
                      hovertemplate='%{y:' + fmt + '}')

def _euro(v):
    return ('+' if v >= 0 else '−') + f'€{abs(v):,.0f}'

def _chart(fig, title, ytitle='Units', height=300):
    fig.update_layout(title=dict(text=title, font=dict(size=14), x=0, y=.98), width=WIDTH, height=height, template='plotly_white',
                      margin=dict(l=55, r=10, t=70 if title else 40, b=35), font=dict(color=INK, size=11), yaxis_title=ytitle,
                      legend=dict(orientation='h', y=1.02, yanchor='bottom', x=0))
    return '<div class="chart">' + fig.to_html(full_html=False, include_plotlyjs=False,
                                               config={'displayModeBar': False, 'responsive': False}) + '</div>'

def _table(rows, columns):
    """columns = [(key, label, format)]"""
    if not len(rows):
        return '<p>None.</p>'
    def cell(v, f):
        if v is None or (not isinstance(v, str) and pd.isna(v)):
            return '–'
        return e(f.format(v) if f else str(v))
    head = ''.join(f'<th>{e(label)}</th>' for _, label, _ in columns)
    body = ''.join('<tr>' + ''.join(f'<td>{cell(r[k], f)}</td>' for k, _, f in columns) + '</tr>' for r in rows)
    return f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'

def plain_checks(r, n):
    """The warnings of one series in everyday words."""
    out = [r['Why'].replace(' · ', '. ') + '.'] if r['Why'] else []
    if r['Own method']:
        out.append(f'The planner chose another method than the recommended one ({r["Recommended"]}).')
    if pd.notna(r['Product bias']) and r['Product bias'] <= STRONG_BIAS:
        out.append(f'The forecast was raised about {r["Adjust factor"]:.1f} times because this method was often too low in past tests.')
    return out

def _flag(status):
    return status, {dx.UNTESTED: 'red', dx.CHECK: 'amber', dx.CLEAR: 'grey'}[status]

def build(*, D, BT, tables, E, log, choice, order, weeks, discounts, discount, margin, today):
    n = len(weeks)
    first, last = f'{weeks[0]:%d %b %Y}', f'{weeks[-1]:%d %b %Y}'
    ev, lg = E.set_index('Series'), log.set_index('Series')
    series = [s for s in order if s in ev.index]
    done = [s for s in series if lg.at[s, 'Reviewed'] == 'Reviewed']
    todo = [s for s in series if s not in done]
    decided = sum(int(lg.at[s, 'Decided total']) for s in done)
    open_total = sum(int(lg.at[s, 'Suggested total']) for s in todo)
    value = {s: int(lg.at[s, 'Decided total']) if s in done else int(lg.at[s, 'Suggested total']) for s in series}
    change = {s: value[s] / ev.at[s, 'Recent total'] - 1 if ev.at[s, 'Recent total'] > 0 else None for s in series}

    def versus(s):
        if change[s] is None:
            return 'no recent sales to compare'
        if abs(change[s]) < .005:
            return f'about the same as the last {n} weeks'
        return f'{abs(change[s]):.0%} {"above" if change[s] > 0 else "below"} the last {n} weeks'

    out = []
    add = out.append
    add(f'<h1>Demand report: next {n} weeks</h1><p class="sub">Week dates {first} to {last}. Created {today:%d %b %Y} from sales up to '
        f'{D.Week.max():%d %b %Y}.</p>')

    # ---------- page 1: the answer
    if not todo:
        headline = f'All {len(series)} series are decided: {decided:,} units.'
    elif done:
        headline = f'{len(done)} of {len(series)} series are decided ({decided:,} units). {len(todo)} are still open.'
    else:
        headline = f'No series is decided yet. All {len(series)} numbers below are forecast suggestions.'
    add(f'<div class="answer">{headline}</div>')
    add('<div class="cards">'
        f'<div><span>Decided ({len(done)} series)</span><b>{decided:,}</b><i>units</i></div>'
        f'<div><span>Still open ({len(todo)} series)</span><b>{open_total:,}</b><i>units suggested, not decided</i></div></div>')

    add(f'<h2>The numbers</h2>')
    rows = ''
    for s in series:
        text, color = _flag(ev.at[s, 'Status'])
        state = '<span class="tag done">Decided</span>' if s in done else '<span class="tag open">Open</span>'
        ch = '–' if change[s] is None else f'{change[s]:+.0%}'
        rows += (f'<tr><td><b>{e(s)}</b></td><td class="num">{ev.at[s, "Recent total"]:,.0f}</td><td class="num"><b>{value[s]:,}</b></td>'
                 f'<td class="num">{ch}</td><td>{state}</td><td><span class="tag {color}">{text}</span></td></tr>')
    add(f'<table><thead><tr><th>Series</th><th class="num">Sold, last {n} weeks</th><th class="num">Units for next {n} weeks</th>'
        '<th class="num">Change</th><th>Decision</th><th>Warning</th></tr></thead><tbody>' + rows + '</tbody></table>')
    add('<p class="key"><b>Open</b>: the number is only the forecast suggestion. <b>Judgement only</b>: accuracy cannot be tested. '
        '<b>Check first</b>: something needs explaining. <b>No warning</b> does not mean the number is accurate.</p>')

    flagged = [s for s in series if plain_checks(ev.loc[s], n)]
    add('<h2>Check before the meeting</h2>')
    if flagged:
        groups = {}
        for s in flagged:
            for text in plain_checks(ev.loc[s], n):
                groups.setdefault(s, []).append(text)
        add('<ul>' + ''.join(f'<li><b>{e(s)}:</b> {e(" ".join(t))}</li>' for s, t in groups.items()) + '</ul>')
    else:
        add('<p>No series has a specific warning.</p>')
    low = int((E.Bias <= dx.LOW_BIAS).sum())
    if low:
        add(f'<div class="note"><b>Applies to the whole report:</b> in past tests, {low} of {len(E)} series were forecast at least '
            f'{abs(dx.LOW_BIAS):.0%} too low. Where possible the numbers are raised to correct this. That correction has not been '
            'tested on its own.</div>')

    f = go.Figure()
    f.add_trace(go.Bar(x=series, y=[ev.at[s, 'Recent total'] for s in series], name=f'Sold, last {n} weeks', marker_color='#b9b9b9'))
    f.add_trace(go.Bar(x=series, y=[value[s] if s in done else None for s in series], name='Next: decided', marker_color=COLORS[0]))
    f.add_trace(go.Bar(x=series, y=[None if s in done else value[s] for s in series], name='Next: open (suggested)',
                       marker=dict(color='#ffffff', line=dict(color=COLORS[0], width=1.5), pattern=dict(shape='/', fgcolor=COLORS[0]))))
    f.update_layout(barmode='group')
    f.for_each_trace(lambda t: t.update(offsetgroup='last' if 'Sold' in t.name else 'next'))
    add('<div class="block"><h3>Last period compared with next period</h3>' + _chart(f, '', height=300) + '</div>')

    # ---------- series pages
    add('<h2>Series by series</h2><p>Black = what was sold. Blue = forecast for the next 13 weeks. '
        'Shaded = the weeks of this plan.</p>')
    fc = tables['Forecast_52w']
    for s in series:
        r, row = ev.loc[s], lg.loc[s]
        g = D[D.series == s].tail(52)
        t = fc[fc.series == s].head(13)
        w = pd.to_datetime(t.Week)
        column = 'forecast_planning' if r['Suggested'] == dx.PLANNING else 'forecast_mape'
        f = go.Figure([_line(g.Week, g.units, 'Sold', INK, width=1.5), _line(w, t[column].astype(float), 'Forecast', COLORS[0], width=3)])
        f.add_vrect(x0=weeks[0] - pd.Timedelta(days=3), x1=weeks[-1] + pd.Timedelta(days=3), fillcolor=COLORS[0], opacity=.08, line_width=0)
        state = 'decided' if s in done else 'open, forecast suggestion'
        text = f'<p><b>{value[s]:,} units</b> ({state}), {versus(s)}.</p>'
        if s in done and row['Basis'] == dx.MY_OWN:
            text += (f'<p>This is the planner\'s own number; the forecast suggests {int(row["Suggested total"]):,}. The blue line '
                     'shows the forecast, not the own number.</p>')
        if row['Reason / note']:
            text += f'<p>Planner\'s reason: {e(row["Reason / note"])}</p>'
        checks = plain_checks(r, n)
        if checks:
            text += f'<p class="warn {_flag(r["Status"])[1]}">{e(" ".join(checks))}</p>'
        add(f'<div class="block"><h3>{e(s)}</h3>{text}' + _chart(f, '', height=220) + '</div>')

    # ---------- appendix
    add('<h2 class="newpage">Appendix A: sales history</h2>')
    sh = ins.shares(D)
    top = sh.iloc[sh['Share, history used'].to_numpy().argmax()]
    small = sh.iloc[sh['Share, history used'].to_numpy().argmin()]
    f = go.Figure(go.Bar(x=[f'Product {p}' for p in sh.Product], y=sh['Share, history used'], marker_color=COLORS[0],
                         text=[f'{v:.1%}' for v in sh['Share, history used']], textposition='outside', cliponaxis=False))
    f.update_yaxes(tickformat='.0%')
    add(f'<div class="block"><h3>Product {e(str(top.Product))} has the largest share of units ({top["Share, history used"]:.0%}), '
        f'product {e(str(small.Product))} the smallest ({small["Share, history used"]:.0%})</h3>' + _chart(f, '', 'Share of units', 260) + '</div>')
    regions = list(dict.fromkeys(s.rsplit(' ', 1)[0] for s in order))
    for product, g in D.groupby('product'):
        f = go.Figure()
        for s, part in g.groupby('series', sort=False):
            f.add_trace(_line(part.Week, part.units, s, COLORS[regions.index(s.rsplit(' ', 1)[0]) % len(COLORS)], width=1.5))
        add(f'<div class="block"><h3>Weekly sales, product {e(str(product))}</h3>' + _chart(f, '', height=220) + '</div>')

    add('<h2 class="newpage">Appendix B: how reliable are the forecasts?</h2>'
        '<p><b>Error</b> (MAPE) = how far the weekly forecast was from actual sales on average, in past tests. Lower is better. '
        '<b>Too low / too high</b> (bias) = whether the 13-week total missed downwards or upwards.</p>')
    used = [ev.at[s, 'MAPE'] for s in series]
    naive = [ev.at[s, 'Naive MAPE'] for s in series]
    both = [(a, b) for a, b in zip(used, naive) if pd.notna(a) and pd.notna(b)]
    better = sum(a < b for a, b in both)
    f = go.Figure([go.Bar(x=series, y=used, name='Selected method', marker_color=COLORS[0]),
                   go.Bar(x=series, y=naive, name='Simple benchmark: repeat last week', marker_color='#b9b9b9')])
    f.update_yaxes(tickformat='.0%')
    f.update_layout(barmode='group')
    add(f'<div class="block"><h3>The selected method had a smaller error than the benchmark in {better} of {len(both)} series</h3>'
        + _chart(f, '', 'Error (lower is better)', 280) + '</div>')
    detail = []
    for s in series:
        r = ev.loc[s]
        method = r['Method'] + (f' (planner choice; recommended: {r["Recommended"]})' if r['Own method'] else '')
        bias = '–' if pd.isna(r['Bias']) else f'{abs(r["Bias"]):.0%} {"too low" if r["Bias"] < 0 else "too high"}'
        detail.append({'s': s, 'm': method, 'mape': '–' if pd.isna(r['MAPE']) else f'{r["MAPE"]:.0%}', 'bias': bias,
                       'raw': f'{r["Forecast total"]:,.0f}',
                       'adj': '–' if pd.isna(r['Planning total']) else f'{r["Planning total"]:,.0f}'})
    add(_table(detail, [('s', 'Series', None), ('m', 'Method', None), ('mape', 'Error', None), ('bias', 'Past total was', None),
                        ('raw', 'Forecast before correction', None), ('adj', 'After correction', None)]))
    add('<p>Products with a new price level cannot be tested properly. Team method choices used these same test dates, so their '
        'errors are likely optimistic.</p>')

    add('<h2>Appendix C: did past price cuts pay off?</h2>')
    P = discounts[discounts.evaluable] if len(discounts) else discounts
    if not len(P):
        add('<p>No discounted week could be evaluated.</p>')
    else:
        rev, gp = int((P.revenue_delta > 0).sum()), int((P.gp_delta > 0).sum())
        add(f'<div class="answer small">Of {len(P)} past discount weeks, {rev} earned more revenue than expected without the cut, '
            f'but only {gp} earned more profit (assumed {margin:.0%} margin).</div>')
        add(f'<p>A discount week is at least {discount:.0%} below the regular price. Estimated total difference: revenue '
            f'{_euro(P.revenue_delta.sum())}, gross profit {_euro(P.gp_delta.sum())}.</p>')
        R = dx.region_comparison(P)
        add(_table(R.to_dict('records'), [('Product', 'Product', None), ('Region', 'Region', None),
                   ('Beat revenue break-even', 'Revenue paid off', None), ('Beat profit break-even', 'Profit paid off', None)]))
        add('<p>These are estimates from past weeks without a controlled test. They do not prove that the discount caused the change. '
            'The forecast in this report does not include any planned price cut.</p>')

    add('<h2>Before using these numbers</h2><ul><li>They are demand figures, not order quantities: stock, lead time and costs are not in the data.</li>'
        '<li>Planned price cuts are not built into the forecast.</li></ul>')

    style = """body{font-family:Arial,Helvetica,sans-serif;color:#191919;background:#fff;max-width:760px;margin:24px auto;padding:0 16px}
h1{font-size:25px;margin-bottom:2px}h2{font-size:18px;margin-top:26px;border-bottom:2px solid #257de0;padding-bottom:4px}
h3{font-size:14px;margin:14px 0 4px}p,li{font-size:13px;line-height:1.5}li{margin-bottom:4px}.sub{color:#555;margin-top:0}
.answer{background:#e9f2fd;border-left:6px solid #257de0;padding:12px 14px;font-size:17px;font-weight:bold;margin:12px 0}
.answer.small{font-size:14px}.cards{display:flex;gap:12px}.cards div{flex:1;border:1px solid #ccc;border-radius:6px;padding:10px 14px}
.cards span,.cards i{display:block;font-size:12px;color:#555;font-style:normal}.cards b{font-size:26px}
table{border-collapse:collapse;width:100%;font-size:12px}th,td{border:1px solid #ccc;padding:5px 7px;text-align:left;vertical-align:top}
th{background:#f3f3f1}.num{text-align:right}.tag{display:inline-block;padding:1px 7px;border-radius:9px;font-size:11px;white-space:nowrap}
.tag.done{background:#257de0;color:#fff}.tag.open{border:1px solid #257de0;color:#14538f}.tag.red,.warn.red{background:#fde2e2;color:#8a1c1c}
.tag.amber,.warn.amber{background:#fff0c9;color:#6b4a00}.tag.grey,.warn.grey{background:#eeeeee;color:#333}
.warn{padding:6px 10px;border-radius:4px}.key{font-size:11.5px;color:#444}.note{border:1px solid #e0b040;background:#fff9e8;padding:8px 12px;font-size:12.5px}
.chart,.block,tr{break-inside:avoid}h2,h3{break-after:avoid}button{font-size:13px;padding:7px 14px;cursor:pointer}
@media print{button{display:none}.newpage{break-before:page}@page{size:A4;margin:12mm}body{margin:0;padding:0}
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}}"""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Demand report</title><style>{style}</style>'
            f'<script>{get_plotlyjs()}</script></head><body><button onclick="window.print()">Print or save as PDF</button>'
            + ''.join(out) + '</body></html>')
