"""
Hafen & Home demand planning - forecasting logic (reference implementation for the suite).
Input : the raw weekly_sales_price_data_shared.xls (sheet 1 = units, sheet 2 = prices; wide: Week + one column per series).
Output: 13-week forecast CSV, 52-week indicative forecast, backtest detail (MAPE + bias per method x series x origin).
Usage : python forecast_logic.py <data file> <output dir> [overrides.json]
All rules are generic: nothing refers to a specific product, region or date.
"""
import numpy as np, pandas as pd, itertools, warnings
warnings.filterwarnings('ignore')
from statsmodels.tsa.statespace.sarimax import SARIMAX

# ---------------------------------------------------------------- 1. data preparation
def load_raw(path):
    x=pd.ExcelFile(path); S=pd.read_excel(x,x.sheet_names[0]); P=pd.read_excel(x,x.sheet_names[1])
    S['Week']=pd.to_datetime(S.Week); P['Week']=pd.to_datetime(P.Week)
    for t in (S,P):
        for c in t.columns.drop('Week'): t[c]=pd.to_numeric(t[c],errors='coerce').astype(float)   # numbers stored as text
    L=S.melt('Week',var_name='series',value_name='units').merge(P.melt('Week',var_name='series',value_name='price'),on=['Week','series'])
    L['product']=L.series.str.split(' ').str[-1]          # 'North 1' -> '1'
    L['position']=L.series.map({c:i for i,c in enumerate(c for c in S.columns if c!='Week')})   # column order of the uploaded file
    return L.sort_values(['series','Week']).reset_index(drop=True)

def prepare(L, regime_threshold=0.5):
    """Rules: (a) a series starts at the first week opening 4 consecutive weeks with sales>0 and a price;
    (b) missing prices are carried forward; (c) a new price regime starts at week t when the price at t AND the
    Q75 of weeks t..t+7 both differ from the Q75 of the previous 8 weeks by more than 50% in the same direction;
    (d) relative price = price / Q75 of up to 13 prior weeks in the same regime (needs >=3, else 1)."""
    hist=L[L.units.notna()].copy(); out=[]
    for s,g in hist.groupby('series'):
        g=g.copy()
        ok=((g.units>0)&g.price.notna()).astype(int).rolling(4).sum().shift(-3).fillna(0)>=4
        g['eligible']=g.Week>=g.Week[ok.values].min()
        g['mprice']=g.price.ffill()
        p=g.mprice.values; e=g.eligible.values; reg=np.zeros(len(g),int); r=0; last=None
        for i in range(len(g)):
            if not e[i]: continue
            if last is None: last=i
            prev=p[max(last,i-8):i]; nxt=p[i:i+8]
            if len(prev)>=8 and len(nxt)>=8:
                b=np.quantile(prev,.75); a=np.quantile(nxt,.75)
                if abs(p[i]/b-1)>regime_threshold and abs(a/b-1)>regime_threshold and np.sign(p[i]/b-1)==np.sign(a/b-1): r+=1; last=i
            reg[i]=r
        g['regime']=reg
        rp=np.ones(len(g))
        for i in range(len(g)):
            pr=[p[j] for j in range(max(0,i-13),i) if reg[j]==reg[i] and e[j] and not np.isnan(p[j])]
            if len(pr)>=3: rp[i]=p[i]/np.quantile(pr,.75)
        g['rp']=rp
        # end-of-series warning: last week >50% away from the Q75 of the previous 8 weeks
        g['end_flag']=False
        if len(g)>9 and abs(p[-1]/np.quantile(p[-9:-1],.75)-1)>regime_threshold: g.loc[g.index[-1],'end_flag']=True
        out.append(g[g.eligible])
    return pd.concat(out)

def is_lifecycle(prod_df):
    """Lifecycle-driven product = at least one price-regime change (rule c)."""
    return prod_df.regime.max()>0

# ---------------------------------------------------------------- 2. seasonal index
def seasonal_index(train):
    """Multiplicative monthly index per product (Module 6 TES steps): for each region fit a linear trend
    a+b*t, take actual / trend, average the ratios by calendar month across both regions, normalise to mean 1.
    Peak weeks are kept. Lifecycle products get 1.0 for every month."""
    idx={}
    for prod,g in train.groupby('product'):
        if is_lifecycle(g): idx[prod]={m:1.0 for m in range(1,13)}; continue
        ratios=[]; unstable=False
        for s,gs in g.groupby('series'):
            t=np.arange(len(gs)); b,a=np.polyfit(t,gs.units.values,1); trend=a+b*t
            if trend.min()<=0.1*gs.units.mean(): unstable=True      # guard: trend line near or below zero
            ratios.append(pd.DataFrame({'m':gs.Week.dt.month.values,'r':gs.units.values/trend}))
        if unstable: idx[prod]={m:1.0 for m in range(1,13)}; continue
        R=pd.concat(ratios).groupby('m').r.mean().reindex(range(1,13)).fillna(1.0)
        idx[prod]=(R/R.mean()).to_dict()
    return idx

# ---------------------------------------------------------------- 3. methods
def ses_fit(y):                       # alpha by grid 0.05..0.95 minimising in-sample one-step SSE; level starts at mean of first 4
    best=None
    for a in np.arange(.05,1.0,.05):
        l=y[:4].mean(); sse=0
        for v in y: sse+=(v-l)**2; l=a*v+(1-a)*l
        if best is None or sse<best[0]: best=(sse,a,l)
    return best[1],best[2]
def holt_fit(y):                      # alpha, beta grid 0.05..0.95 step 0.1; trend starts at (mean wk5-8 - mean wk1-4)/4
    best=None
    for a in np.arange(.05,1.0,.1):
        for b in np.arange(.05,1.0,.1):
            l=y[:4].mean(); tr=(y[4:8].mean()-y[:4].mean())/4 if len(y)>=8 else 0; sse=0
            for v in y:
                sse+=(v-l-tr)**2; ln=a*v+(1-a)*(l+tr); tr=b*(ln-l)+(1-b)*tr; l=ln
            if best is None or sse<best[0]: best=(sse,a,b,l,tr)
    return best[1:]
def arimax(ly,lx,lxf,h):              # ARIMA(p,d,q)+exog on log units; p,q in 0..2, d in 0..1, chosen by AIC
    best=None
    for p,d,q in itertools.product(range(3),range(2),range(3)):
        if p+q==0 and d==0: continue
        try:
            m=SARIMAX(ly,exog=lx,order=(p,d,q),trend='c' if d==0 else 'n').fit(disp=False)
            if best is None or m.aic<best[0]: best=(m.aic,m,(p,d,q))
        except Exception: pass
    return np.asarray(best[1].forecast(h,exog=lxf)),best[2]
def phase_weighted(y, w={'ramp-up':0,'peak':0,'steady':0.25,'trough':2}, decay=0.7):
    """Lifecycle method on the current regime: tag weeks ramp-up (first 3), peak (>1.5x median), trough (<0.5x median),
    steady (rest); weighted average with phase weight x decay^(weeks ago). Weights are fixed judgement values; the
    backtest below does not validate them on a new price regime (see README, section 8)."""
    m=np.median(y); lab=['ramp-up' if j<3 else 'peak' if v>1.5*m else 'trough' if v<.5*m else 'steady' for j,v in enumerate(y)]
    wt=np.array([w[l] for l in lab])*decay**np.arange(len(y))[::-1]
    return np.dot(wt,y)/wt.sum() if wt.sum()>0 else m

MIN_TRAIN=26                     # weeks needed to fit a series
ORIGIN_OFFSETS=(53,40,36,32,28,24,20,16,13)   # weeks counted back from the end of the history
LEVEL_WARNING=0.30               # warn if the 52-week total differs from the last 52 weeks by more than this

METHODS=['Naive','Moving average (13w)','SES','Holt (trend)','Holt-Winters (seasonal)','Regression (price)','ARIMAX (price)','Combination','Robust seasonal level','Phase-weighted level']
def forecast_all(g, weeks, idx, lifecycle):
    """All methods from one forecast origin. g = eligible history of one series (oldest first)."""
    if lifecycle:
        cur=g[g.regime==g.regime.iloc[-1]]
        if len(cur)>=12: g=cur                     # fit lifecycle products on the current regime only
    y=g.units.values.astype(float); h=len(weeks); prod=g['product'].iloc[0]
    ctr=np.array([idx[prod][m] for m in g.Week.dt.month]); cf=np.array([idx[prod][w.month] for w in weeks])
    rp=g.rp.values; frp=np.repeat(np.exp(np.log(rp[-26:]).mean()),h)   # future price: 26-week average relative price incl. promotions
    o={}
    o['Naive']=np.repeat(y[-1],h)
    o['Moving average (13w)']=np.repeat(y[-13:].mean(),h)
    a,l=ses_fit(y); o['SES']=np.repeat(l,h)
    a,b,l,tr=holt_fit(y); o['Holt (trend)']=l+tr*np.arange(1,h+1)
    yd=y/ctr; a,b,l,tr=holt_fit(yd); o['Holt-Winters (seasonal)']=(l+tr*np.arange(1,h+1))*cf
    X=np.column_stack([np.ones(len(y)),np.log(rp),np.log(ctr),np.arange(len(y))])
    beta=np.linalg.lstsq(X,np.log(np.maximum(y,1)),rcond=None)[0]
    o['Regression (price)']=np.exp(np.column_stack([np.ones(h),np.log(frp),np.log(cf),len(y)+np.arange(h)])@beta)
    f,order=arimax(np.log(np.maximum(yd,1)),np.log(rp),np.log(frp),h); o['ARIMAX (price)']=np.exp(f)*cf
    o['Combination']=np.mean([o[k] for k in ['SES','Holt-Winters (seasonal)','Regression (price)','ARIMAX (price)']],axis=0)
    v=np.maximum(yd[-13:],1e-9); s_=np.argsort(v); cw=np.cumsum((1/v)[s_])/(1/v).sum()
    o['Robust seasonal level']=np.repeat(v[s_][np.searchsorted(cw,.5)],h)*cf       # 1/y-weighted median = MAPE-optimal level
    o['Phase-weighted level']=np.repeat(phase_weighted(y),h)
    return o, {'arimax_order':order,'price_elasticity':beta[1],'future_rel_price':frp[0]}

# ---------------------------------------------------------------- 4. backtest and selection
def backtest(L, D, origins):
    """Rolling origin: everything (series start, regimes, relative price, index, fits) is rebuilt from data before the origin.
    MAPE skips weeks with zero actuals. lifecycle_at_origin shows whether a regime change was already detectable."""
    rows=[]; weeks=sorted(D.Week.unique())
    for o in origins:
        tw=[pd.Timestamp(w) for w in weeks[o:o+13]]; tr=prepare(L[L.Week<tw[0]]); idx=seasonal_index(tr)
        life={p:is_lifecycle(gp) for p,gp in tr.groupby('product')}
        for s,g in tr.groupby('series'):
            a=D[(D.series==s)&D.Week.isin(tw)].units.values.astype(float)
            if len(g)<MIN_TRAIN or len(a)==0 or not (a>0).any(): continue
            prod=g['product'].iloc[0]
            fc,_=forecast_all(g,tw[:len(a)],idx,life[prod])
            for m,f in fc.items():
                rows.append(dict(origin=str(tw[0].date()),series=s,product=prod,method=m,
                                 MAPE=np.mean(np.abs(f-a)[a>0]/a[a>0]),bias=(f.sum()-a.sum())/a.sum(),
                                 lifecycle_at_origin=life[prod]))
    return pd.DataFrame(rows)

def select_methods(BT, products, lifecycle_products):
    """Per product (regions pooled): lowest mean MAPE over all backtest origins. Lifecycle products: phase-weighted level.
    A product without any backtest result falls back to the 13-week moving average."""
    choice={}
    for p in products:
        g=BT[(BT['product']==p)&(BT.method!='Phase-weighted level')]
        if p in lifecycle_products: choice[p]='Phase-weighted level'
        elif len(g)==0: choice[p]='Moving average (13w)'
        else: choice[p]=g.groupby('method').MAPE.mean().idxmin()
    return choice

def make_origins(n_weeks):
    """Backtest origins counted back from the last week, so new data is always tested. Offset 13 = latest holdout,
    offset 53 = same season as the forecast period."""
    return [n_weeks-k for k in sorted(ORIGIN_OFFSETS,reverse=True) if n_weeks-k>=MIN_TRAIN]

def run(path, extend=52):
    L=load_raw(path); D=prepare(L); weeks=sorted(D.Week.unique())
    origins=make_origins(len(weeks))
    if not origins: raise ValueError(f'Not enough history: {len(weeks)} weeks, need at least {MIN_TRAIN+13}.')
    BT=backtest(L,D,origins)
    if BT.empty: raise ValueError(f'No series has {MIN_TRAIN} usable weeks before any backtest origin.')
    products=list(D['product'].unique())
    life={p for p,gp in D.groupby('product') if is_lifecycle(gp)}
    choice=select_methods(BT,products,life)
    fut=[pd.Timestamp(weeks[-1])+pd.Timedelta(weeks=i+1) for i in range(extend)]
    idx=seasonal_index(D); F={}; info={}
    for s,g in D.groupby('series'):
        if len(g)<MIN_TRAIN or g.Week.max()<weeks[-1]: continue
        fc,inf=forecast_all(g,fut,idx,g['product'].iloc[0] in life); F[s]=fc; info[s]=inf
    order=list(L[['series','position']].drop_duplicates().sort_values('position').series)
    return D,BT,choice,F,info,fut,idx,life,order,origins

# ---------------------------------------------------------------- 5. outputs
def build_outputs(result, overrides=None):
    """Turns the result of run() into the output tables. The command line and the web app both use this function.
    overrides = optional {product: method}: the planner's choices on top of the generic default."""
    D,BT,default,F,info,fut,idx,life,order,origins=result
    out={}
    overrides=overrides or {}
    for p,m in overrides.items():
        if m not in METHODS: raise ValueError(f'Unknown method in overrides: {m}')
        if p not in default: print(f'WARNING: override for unknown product {p!r} ignored')
    choice={p:overrides.get(p,m) for p,m in default.items()}
    prod_of=D.drop_duplicates('series').set_index('series')['product'].to_dict()
    skipped=[s for s in order if s not in F]
    if skipped: print('WARNING: no forecast (not enough usable history):',skipped)
    done=[s for s in order if s in F]
    bias=BT.groupby(['product','method']).bias.mean()
    # 13-week CSV (submission format); a series without a forecast keeps an empty column
    csv=pd.DataFrame({'Week':[w.strftime('%Y-%m-%d') for w in fut[:13]]})
    for s in order: csv[s]=np.round(F[s][choice[prod_of[s]]][:13]).astype(int) if s in F else pd.NA
    out['Demand_Forecast_13w']=csv
    # 52-week view. Planning forecast only for weeks 1-13, because the bias was measured on 13-week horizons.
    rows=[]
    for s in done:
        p=prod_of[s]; m=choice[p]
        b=None if p in life else bias.get((p,m))      # lifecycle or untested: no bias correction
        corr=1+b if b is not None and b>-0.9 else 1.0
        past=D[D.series==s].units
        ratio=float(F[s][m][:52].sum()/past.tail(52).sum()) if len(past)>=52 and past.tail(52).sum()>0 else None
        warn=''
        if ratio is not None and abs(ratio-1)>LEVEL_WARNING:
            warn=f'52-week total is {ratio:.2f}x the last 52 weeks of actuals'
        for i,w in enumerate(fut):
            f=F[s][m][i]; rows.append(dict(Week=w.strftime('%Y-%m-%d'),series=s,method=m,forecast_mape=round(f),
                 forecast_planning=round(f/corr) if i<13 else pd.NA,backtest_bias=round(b,3) if b is not None else pd.NA,
                 status='firm (weeks 1-13)' if i<13 else 'indicative only (weeks 14-52)',level_warning=warn))
    out['Forecast_52w']=pd.DataFrame(rows)
    # all methods, 52 weeks
    rows=[dict(Week=w.strftime('%Y-%m-%d'),series=s,method=m,forecast=round(v[i])) for s in done for m,v in F[s].items() for i,w in enumerate(fut)]
    out['Forecast_All_Methods_52w']=pd.DataFrame(rows)
    # backtest detail and summary
    out['Backtest_Detail']=BT.round(4)
    S=BT.groupby(['series','method']).agg(MAPE_all_origins=('MAPE','mean'),bias_all_origins=('bias','mean'),
        n_origins=('origin','size'),n_origins_with_new_regime=('lifecycle_at_origin','sum')).reset_index()
    weeks=sorted(D.Week.unique())
    for name,k in (('official',13),('same_season',53)):
        day=str(pd.Timestamp(weeks[len(weeks)-k]).date()) if len(weeks)-k in origins else None
        part=BT[BT.origin==day].set_index(['series','method'])[['MAPE','bias']].rename(columns={'MAPE':f'MAPE_{name}','bias':f'bias_{name}'})
        S=S.join(part,on=['series','method'])
    S['selected']=[choice.get(prod_of[s])==m for s,m in zip(S.series,S.method)]
    out['Backtest_Summary']=S.round(4)
    out['Model_Parameters']=pd.DataFrame([dict(series=s,**{k:(str(v) if isinstance(v,tuple) else round(float(v),4)) for k,v in info[s].items()}) for s in done])
    out['Seasonal_Index']=pd.DataFrame(idx).rename_axis('month').round(4).reset_index()
    return out,{'generic_default':default,'used':choice,'products_with_new_regime':sorted(life),'skipped':skipped}

def write_outputs(path, outdir, overrides=None):
    import os; os.makedirs(outdir,exist_ok=True)
    tables,meta=build_outputs(run(path),overrides)
    for name,t in tables.items(): t.to_csv(f'{outdir}/{name}.csv',index=False)
    return meta

if __name__=='__main__':
    import sys, json
    a=sys.argv[1:]
    ov=json.load(open(a[2])) if len(a)>2 else None
    print(write_outputs(a[0] if a else 'weekly_sales_price_data_shared.xls', a[1] if len(a)>1 else 'outputs', ov))
