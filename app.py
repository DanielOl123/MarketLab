import os, math, random, time
from pathlib import Path
import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from engine import frame,indicators,clean,backtest

app=FastAPI(title='MarketLab',version='0.3.0')

def get(url,params=None):
    r=requests.get(url,params=params,timeout=15);r.raise_for_status();return r.json()

def row(t,o,h,l,c,v):return dict(time=int(t),open=float(o),high=float(h),low=float(l),close=float(c),volume=float(v))

@app.get('/api/demo')
def demo():
    rng=random.Random(42); p=100; rows=[]
    for i in range(500):
        o=p;p=max(1,p*(1+.001+.012*math.sin(i/17)+rng.gauss(0,.009)));rows.append(row(1704067200+i*3600,o,max(o,p)*1.003,min(o,p)*.997,p,rng.randint(10,500)))
    return {'rows':rows,'kind':'ohlcv','label':'DEMO — synthetic data'}

@app.get('/api/kraken')
def kraken(pair:str='XBTUSD',interval:int=60):
    if interval not in [1,5,15,30,60,240,1440,10080,21600] or len(pair)>30:raise HTTPException(400,'Invalid pair/interval')
    try:
        j=get('https://api.kraken.com/0/public/OHLC',{'pair':pair,'interval':interval})
        if j.get('error'):raise ValueError(str(j['error']))
        data=next(v for k,v in j['result'].items() if k!='last')
        rows=[row(x[0],x[1],x[2],x[3],x[4],x[6]) for x in data[:-1]] # last bar is not committed
        frame(rows);return {'rows':rows,'kind':'ohlcv','label':f'Kraken {pair} · {interval}m · closed candles'}
    except Exception as e:raise HTTPException(502,str(e))

@app.get('/api/polymarket/search')
def poly_search(q:str=Query(min_length=2,max_length=100)):
    try:
        j=get('https://gamma-api.polymarket.com/public-search',{'q':q,'limit_per_type':10});out=[]
        import json
        for event in j.get('events',[]) or []:
            for m in event.get('markets',[]) or []:
                tokens=m.get('clobTokenIds') or []; outcomes=m.get('outcomes') or []
                if isinstance(tokens,str):tokens=json.loads(tokens)
                if isinstance(outcomes,str):outcomes=json.loads(outcomes)
                for t,o in zip(tokens,outcomes):out.append({'token':str(t),'label':f"{m.get('question','Market')} — {o}"})
        return out[:100]
    except Exception as e:raise HTTPException(502,str(e))

@app.get('/api/polymarket')
def poly(token:str=Query(min_length=1,max_length=100),fidelity:int=60):
    if not token.isdigit() or not 1<=fidelity<=1440:raise HTTPException(400,'Invalid token or fidelity')
    try:
        j=get('https://clob.polymarket.com/prices-history',{'market':token,'interval':'max','fidelity':fidelity})
        points={int(x['t']):float(x['p']) for x in j['history']}; rows=[row(t,p,p,p,p,0) for t,p in sorted(points.items()) if 0<p<=1]
        frame(rows);return {'rows':rows,'kind':'observations','label':'Polymarket · sampled prices (not OHLCV) · zero prices omitted'}
    except Exception as e:raise HTTPException(502,str(e))

@app.get('/api/ibkr')
def ibkr(conid:int,period:str='1m',bar:str='1h'):
    base=os.getenv('IBKR_GATEWAY_URL');
    if not base:raise HTTPException(503,'Set IBKR_GATEWAY_URL on server and authenticate your IBKR gateway; or import CSV')
    if conid<=0 or period not in ['1d','1w','1m','3m','1y'] or bar not in ['1min','5min','15min','1h','1d']:raise HTTPException(400,'Invalid request')
    try:
        # Trusted certificate required; point to a CA bundle if using a private gateway CA.
        r=requests.get(base.rstrip('/')+'/iserver/marketdata/history',params={'conid':conid,'period':period,'bar':bar},timeout=20,verify=os.getenv('IBKR_CA_BUNDLE') or True);r.raise_for_status();j=r.json()
        rows=sorted([row(x['t']/1000,x['o'],x['h'],x['l'],x['c'],x['v']) for x in j['data']],key=lambda x:x['time'])
        rows=rows[:-1] # conservative: omit potentially incomplete final bar
        frame(rows);return {'rows':rows,'kind':'ohlcv','label':f'IBKR {conid} · {bar} · final bar omitted'}
    except Exception as e:raise HTTPException(502,str(e))

class Indicator(BaseModel):
    name:str=Field(max_length=40); expr:str=Field(max_length=500)
class Run(BaseModel):
    rows:list[dict]=Field(max_length=50000); specs:list[Indicator]=Field(default_factory=list,max_length=20);entry:str='crossup(ema(close, 12), ema(close, 26))';exit:str='crossdown(ema(close, 12), ema(close, 26))';capital:float=10000;fee_bps:float=10;slip_bps:float=5;annual_bars:float=0; simulate:bool=True;kind:str='ohlcv'
@app.post('/api/run')
def run(req:Run):
    try:
        d=frame(req.rows); env=indicators(d,[{'name':i.name,'expr':i.expr} for i in req.specs]); out={'indicators':{k:clean(v) for k,v in env.items()}}
        if req.simulate:
            if req.kind!='ohlcv':raise ValueError('Sampled price history cannot support this OHLC execution simulator')
            out.update(backtest(d,env,req.entry,req.exit,req.capital,req.fee_bps,req.slip_bps,req.annual_bars))
        return out
    except (ValueError,TypeError,SyntaxError,KeyError,OverflowError,ZeroDivisionError) as e:raise HTTPException(400,str(e))
app.mount('/',StaticFiles(directory=Path(__file__).parent/'static',html=True),name='static')
