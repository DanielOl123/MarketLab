"""Causal, long/flat research engine. No order routing or arbitrary code execution."""
import ast, math, operator
import numpy as np
import pandas as pd

FIELDS=['open','high','low','close','volume']

def frame(rows,allow_zero=False):
    if not 2 <= len(rows) <= 50000: raise ValueError('Need 2–50,000 rows')
    d=pd.DataFrame(rows)
    t=pd.to_numeric(d['time'],errors='raise'); d['time']=t.astype('int64')
    if not np.isfinite(t).all() or not (t==d.time).all() or (t<0).any(): raise ValueError('Invalid Unix seconds')
    for k in FIELDS: d[k]=pd.to_numeric(d[k],errors='raise').astype(float)
    if not np.isfinite(d[FIELDS]).all().all() or (d[['open','high','low','close']]<(0 if allow_zero else np.nextafter(0,1))).any().any() or (d.volume<0).any(): raise ValueError('Invalid OHLCV values (prices must be positive)')
    if (d.high<d[['open','close','low']].max(axis=1)).any() or (d.low>d[['open','close','high']].min(axis=1)).any(): raise ValueError('Invalid candle range')
    if not d.time.is_monotonic_increasing or d.time.duplicated().any(): raise ValueError('Times must be strictly increasing')
    return d

def evaluate(expr,d,extra=None):
    if len(expr)>500: raise ValueError('Expression too long')
    root=ast.parse(expr,mode='eval'); env={k:d[k] for k in FIELDS}; env.update({k:pd.to_numeric(d[k],errors='coerce') for k in ('turnover','delta') if k in d}); env.update(extra or {})
    def series(x): return x if isinstance(x,pd.Series) else pd.Series(x,index=d.index)
    def period(n):
        if type(n) not in (int,float) or not math.isfinite(n) or n!=int(n) or not 1<=n<=2000: raise ValueError('Period must be an integer 1–2000')
        return int(n)
    def sma(x,n): n=period(n); return series(x).rolling(n).mean()
    def ema(x,n): n=period(n); return series(x).ewm(span=n,adjust=False,min_periods=n).mean()
    def rsi(x,n):
        n=period(n); delta=series(x).diff(); up=delta.clip(lower=0).ewm(alpha=1/n,adjust=False,min_periods=n).mean(); dn=(-delta.clip(upper=0)).ewm(alpha=1/n,adjust=False,min_periods=n).mean(); out=100-100/(1+up/dn); return out.mask((up==0)&(dn==0),50)
    def cross(a,b): a,b=series(a),series(b); return (a>b)&(a.shift(1)<=b.shift(1))
    def wma(x,n):
        n=period(n); weights=np.arange(1,n+1,dtype=float)
        return series(x).rolling(n).apply(lambda z:float(np.dot(z,weights)/weights.sum()),raw=True)
    def cci(n):
        n=period(n); tp=(d.high+d.low+d.close)/3; mean=tp.rolling(n).mean()
        dev=tp.rolling(n).apply(lambda z:float(np.mean(np.abs(z-z.mean()))),raw=True)
        return (tp-mean)/(0.015*dev)
    def adx(n):
        n=period(n); up=d.high.diff(); down=-d.low.diff()
        plus=up.where((up>down)&(up>0),0.0); minus=down.where((down>up)&(down>0),0.0)
        tr=pd.concat([d.high-d.low,(d.high-d.close.shift()).abs(),(d.low-d.close.shift()).abs()],axis=1).max(axis=1)
        smooth=lambda x:x.ewm(alpha=1/n,adjust=False,min_periods=n).mean()
        p=100*smooth(plus)/smooth(tr); m=100*smooth(minus)/smooth(tr)
        dx=(100*(p-m).abs()/(p+m)).mask((p+m)==0,0)
        return smooth(dx)
    def obv():
        return (np.sign(d.close.diff()).fillna(0)*d.volume).cumsum()
    def mfi(n):
        n=period(n); tp=(d.high+d.low+d.close)/3; money=tp*d.volume
        pos=money.where(tp.diff()>0,0).rolling(n).sum(); neg=money.where(tp.diff()<0,0).rolling(n).sum()
        return (100-100/(1+pos/neg)).mask((pos==0)&(neg==0),50)
    def vwap():
        tp=(d.high+d.low+d.close)/3; days=d.time//86400
        notional=pd.to_numeric(d.turnover,errors='coerce') if 'turnover' in d and pd.to_numeric(d.turnover,errors='coerce').notna().all() else tp*d.volume
        return notional.groupby(days).cumsum()/d.volume.groupby(days).cumsum()
    funcs={'wma':wma,'cci':cci,'adx':adx,'obv':obv,'mfi':mfi,'vwap':vwap,'cvd':lambda:pd.to_numeric(d['delta'],errors='coerce').cumsum(),'sma':sma,'ema':ema,'rsi':rsi,'std':lambda x,n:series(x).rolling(period(n)).std(ddof=0),'highest':lambda x,n:series(x).rolling(period(n)).max(),'lowest':lambda x,n:series(x).rolling(period(n)).min(),'lag':lambda x,n:series(x).shift(period(n)),'crossup':cross,'crossdown':lambda a,b:cross(b,a),'abs':abs,'roc':lambda x,n:series(x).pct_change(period(n),fill_method=None)*100,'atr':lambda n:pd.concat([d.high-d.low,(d.high-d.close.shift()).abs(),(d.low-d.close.shift()).abs()],axis=1).max(axis=1).ewm(alpha=1/period(n),adjust=False,min_periods=period(n)).mean()}
    ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.BitAnd:operator.and_,ast.BitOr:operator.or_,ast.Gt:operator.gt,ast.Lt:operator.lt,ast.GtE:operator.ge,ast.LtE:operator.le,ast.Eq:operator.eq,ast.NotEq:operator.ne}
    if sum(1 for _ in ast.walk(root))>100: raise ValueError('Expression too complex')
    def run(n):
        if isinstance(n,ast.Constant) and type(n.value) in (float,int) and math.isfinite(n.value) and abs(n.value)<=1e12:return n.value
        if isinstance(n,ast.Name) and n.id in env:return env[n.id]
        if isinstance(n,ast.BinOp) and type(n.op) in ops:return ops[type(n.op)](run(n.left),run(n.right))
        if isinstance(n,ast.Compare) and len(n.ops)==1 and type(n.ops[0]) in ops:return ops[type(n.ops[0])](run(n.left),run(n.comparators[0]))
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.USub):return -run(n.operand)
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in funcs and not n.keywords:return funcs[n.func.id](*[run(x) for x in n.args])
        raise ValueError('Unsupported expression; use documented functions')
    return series(run(root.body)).replace([np.inf,-np.inf],np.nan)

def indicators(d, specs, extra=None):
    env={}
    for item in specs:
        name=item['name'];
        if not name.isidentifier() or name in FIELDS+['turnover','delta'] or name in env or name.startswith('_'): raise ValueError('Invalid/duplicate indicator name')
        env[name]=evaluate(item['expr'],d,{**(extra or {}),**env})
    return env

def clean(x):return [None if pd.isna(v) or not math.isfinite(float(v)) else float(v) for v in x]

def backtest(d,env,entry,exit,capital,fee_bps,slip_bps,annual_bars=0):
    if not all(math.isfinite(x) for x in [capital,fee_bps,slip_bps,annual_bars]) or not (0<capital<=1e12 and 0<=fee_bps<=1000 and 0<=slip_bps<=1000 and 0<=annual_bars<=1e8):raise ValueError('Invalid simulation parameters')
    en=evaluate(entry,d,env); ex=evaluate(exit,d,env)
    if not pd.api.types.is_bool_dtype(en) or not pd.api.types.is_bool_dtype(ex):raise ValueError('Entry and exit must be boolean comparisons')
    fee=fee_bps/10000; slip=slip_bps/10000; cash=capital; qty=0.; basis=0.; trades=[]; equity=[]; pending=None
    for i,r in enumerate(d.itertuples(index=False)):
        if pending=='buy' and qty==0:
            p=r.open*(1+slip); basis=cash; qty=cash/(p*(1+fee)); cash=0.; trades.append({'time':int(r.time),'side':'buy','price':p,'qty':qty})
        elif pending=='sell' and qty>0:
            p=r.open*(1-slip); cash=qty*p*(1-fee); trades.append({'time':int(r.time),'side':'sell','price':p,'qty':qty,'pnl':cash-basis});qty=0.
        equity.append(cash+qty*r.close); pending='sell' if qty>0 and bool(ex.iloc[i]) else 'buy' if qty==0 and bool(en.iloc[i]) else None
    eq=np.asarray(equity); dd=1-eq/np.maximum.accumulate(np.r_[capital,eq])[1:]; pnl=[t['pnl'] for t in trades if t['side']=='sell']; wins=[p for p in pnl if p>0]; losses=[p for p in pnl if p<0]; rets=eq[1:]/eq[:-1]-1; sd=rets.std(ddof=1) if len(rets)>1 else 0
    return {'equity':clean(eq),'trades':trades,'metrics':{'net_profit':float(eq[-1]-capital),'return_pct':float((eq[-1]/capital-1)*100),'max_drawdown_pct':float(dd.max()*100),'closed_trades':len(pnl),'win_rate_pct':100*len(wins)/len(pnl) if pnl else None,'profit_factor':sum(wins)/-sum(losses) if losses else None,'sharpe':float(rets.mean()/sd*math.sqrt(annual_bars)) if annual_bars and sd>0 else None,'open_position':qty>0}}


def indicator_available(d, specs, kind, bar_seconds=60, extra=None):
    """Return calculated series only when every required output is finite now."""
    if not specs:return {}
    identifiers=set()
    for spec in specs:
        root=ast.parse(spec['expr'],mode='eval')
        identifiers.update(n.id for n in ast.walk(root) if isinstance(n,ast.Name))
    volume_deps={'volume','obv','mfi','vwap','turnover','delta','cvd'}
    range_deps={'open','high','low','atr','adx','cci','mfi','vwap'}
    if identifiers & volume_deps:
        if kind not in ('ohlcv','poly_ohlcv') or not (d.volume>0).any():return None
        if 'volume_complete' in d and not d.volume_complete.eq(True).all():return None
    if identifiers & {'delta','cvd'} and ('delta' not in d or not np.isfinite(pd.to_numeric(d.delta,errors='coerce')).all()):return None
    if 'turnover' in identifiers and ('turnover' not in d or not np.isfinite(pd.to_numeric(d.turnover,errors='coerce')).all()):return None
    if kind=='observations' and identifiers & range_deps:return None
    if 'vwap' in identifiers and bar_seconds>=86400:return None
    result=indicators(d,specs,extra)
    if not all(len(v)>=2 and pd.notna(v.iloc[-1]) and math.isfinite(float(v.iloc[-1])) and int(v.notna().sum())>=2 for v in result.values()):return None
    return result
