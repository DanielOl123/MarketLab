import os, math, random, time
from pathlib import Path
from datetime import datetime, timezone
from functools import lru_cache
import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from engine import frame,indicators,clean,backtest

app=FastAPI(title='MarketLab',version='0.6.2')

import base64, binascii, secrets, threading
from collections import deque
from fastapi import Request
from fastapi.responses import JSONResponse

# Fail closed on Render if the owner has not configured a strong password.
# Local development remains usable without credentials.
_attempts = deque()
_login_failures = deque()
_attempts_lock = threading.Lock()
_MAX_BODY = 8 * 1024 * 1024

@app.get('/health')
def health():
    return {'status': 'ok'}

@app.middleware('http')
async def protect(request: Request, call_next):
    if request.url.path == '/health' and request.method == 'GET':
        return await call_next(request)
    public = os.getenv('MARKETLAB_PUBLIC') == '1'
    if public and (request.url.path.startswith('/api/ibkr') or request.url.path == '/api/demo'):
        return JSONResponse({'detail': 'Unavailable in public read-only mode'}, status_code=503)
    required = not public and (os.getenv('MARKETLAB_REQUIRE_AUTH') == '1' or bool(os.getenv('RENDER')))
    password = '' if public else os.getenv('MARKETLAB_PASSWORD', '')
    username = os.getenv('MARKETLAB_USERNAME', 'marketlab')
    allow_pin = os.getenv('MARKETLAB_ALLOW_PIN') == '1'
    minimum = 4 if allow_pin else 16
    if required and (len(password) < minimum or not username):
        return JSONResponse({'detail': 'Configure login credentials in hosting environment'}, status_code=503)
    if password:
        authorization = request.headers.get('authorization', '')
        challenge = {'WWW-Authenticate': 'Basic realm="MarketLab", charset="UTF-8"', 'Cache-Control': 'no-store'}
        if not authorization:
            return JSONResponse({'detail': 'Authentication required'}, status_code=401, headers=challenge)
        now = time.monotonic()
        # Global in-process lockout: do not compare guessed credentials during cooldown.
        with _attempts_lock:
            while _login_failures and now - _login_failures[0] >= 900:
                _login_failures.popleft()
            if len(_login_failures) >= 5:
                return JSONResponse({'detail': 'Too many login attempts; try again later'}, status_code=429, headers={'Retry-After': str(max(1, math.ceil(900 - (now - _login_failures[0])))), 'Cache-Control': 'no-store'})
            valid = False
            if authorization.lower().startswith('basic '):
                try:
                    raw = base64.b64decode(authorization[6:], validate=True)
                    name, sep, supplied = raw.partition(b':')
                    valid = bool(sep) & secrets.compare_digest(name, username.encode('utf-8')) & secrets.compare_digest(supplied, password.encode('utf-8'))
                except (ValueError, binascii.Error):
                    pass
            if not valid:
                _login_failures.append(now)
            else:
                _login_failures.clear()
        if not valid:
            return JSONResponse({'detail': 'Authentication required'}, status_code=401, headers=challenge)
    if request.url.path.startswith('/api/'):
        now = time.monotonic()
        with _attempts_lock:
            while _attempts and now - _attempts[0] >= 60:
                _attempts.popleft()
            if len(_attempts) >= 120:
                return JSONResponse({'detail': 'API request limit; retry in one minute'}, status_code=429, headers={'Retry-After': '60'})
            _attempts.append(now)
    if request.method == 'POST':
        if request.headers.get('sec-fetch-site') == 'cross-site':
            return JSONResponse({'detail': 'Cross-site requests denied'}, status_code=403)
        if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
            return JSONResponse({'detail': 'JSON required'}, status_code=415)
        try:
            length = int(request.headers.get('content-length', '-1'))
        except ValueError:
            length = -1
        if length < 0:
            return JSONResponse({'detail': 'Content-Length required'}, status_code=411)
        if length > (2 * 1024 * 1024 if public else _MAX_BODY):
            return JSONResponse({'detail': 'Request exceeds 8 MiB'}, status_code=413)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Content-Security-Policy'] = "frame-ancestors 'self'"
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response


def get(url,params=None):
    r=requests.get(url,params=params,timeout=(4,9),headers={'Accept':'application/json','User-Agent':'MarketLab/0.6'});r.raise_for_status();return r.json()

def row(t,o,h,l,c,v):return dict(time=int(t),open=float(o),high=float(h),low=float(l),close=float(c),volume=float(v))

@app.get('/api/demo')
def demo():
    rng=random.Random(42); p=100; rows=[]
    for i in range(500):
        o=p;p=max(1,p*(1+.001+.012*math.sin(i/17)+rng.gauss(0,.009)));rows.append(row(1704067200+i*3600,o,max(o,p)*1.003,min(o,p)*.997,p,rng.randint(10,500)))
    return {'rows':rows,'kind':'ohlcv','label':'DEMO — synthetic data'}

_pair_cache = {'until': 0, 'pairs': []}
@app.get('/api/kraken/search')
def kraken_search(q: str = Query(min_length=1,max_length=100)):
    try:
        if time.monotonic() >= _pair_cache['until']:
            data=get('https://api.kraken.com/0/public/AssetPairs')
            if data.get('error'): raise ValueError('Kraken search unavailable')
            pairs=[]
            for key, item in data['result'].items():
                symbol=item.get('wsname') or item.get('altname') or key
                if item.get('status') not in (None,'online') or not symbol: continue
                pairs.append({'id':item.get('altname') or key,'label':symbol.replace('XBT','BTC')})
            _pair_cache.update(until=time.monotonic()+300,pairs=pairs)
        normalize=lambda v: ''.join(c for c in v.upper().replace('XBT','BTC') if c.isalnum())
        term=normalize(q)
        if not term: return []
        rows=[p for p in _pair_cache['pairs'] if term in normalize(p['label']) or term in normalize(p['id'])]
        return sorted(rows,key=lambda p:(normalize(p['label'])!=term,not normalize(p['label']).startswith(term),not p['label'].endswith('/USD'),p['label']))[:30]
    except Exception:
        raise HTTPException(502,'Kraken market search is temporarily unavailable')

@app.get('/api/ibkr/search')
def ibkr_search(q: str = Query(min_length=1,max_length=100)):
    base=os.getenv('IBKR_GATEWAY_URL')
    if not base: raise HTTPException(503,'Interactive Brokers is not connected yet. Configure its authenticated gateway first.')
    try:
        r=requests.get(base.rstrip('/')+'/iserver/secdef/search',params={'symbol':q},timeout=20,verify=os.getenv('IBKR_CA_BUNDLE') or True)
        r.raise_for_status()
        out=[]
        for item in r.json():
            if not isinstance(item,dict) or not item.get('conid'): continue
            sections=item.get('sections') or []
            if not any(section.get('secType')=='STK' for section in sections): continue
            out.append({'id':str(item['conid']),'label':str(item.get('symbol') or q)+' — '+str(item.get('companyName') or item.get('description') or ''),'detail':str(item.get('description') or '')})
        return out[:30]
    except Exception:
        raise HTTPException(502,'IBKR search unavailable. Check gateway session and permissions.')

NATIVE_INTERVALS=(1,5,15,30,60,240,1440,10080)
def timeframe(value):
    if value.endswith('M') and value[:-1].isdigit():
        n=int(value[:-1])
        if 1<=n<=12: return ('month',n,1440)
    if value.endswith('W') and value[:-1].isdigit():
        n=int(value[:-1])
        if 1<=n<=52: return ('week',n,10080 if n==1 else 1440)
    if value.endswith('D') and value[:-1].isdigit():
        n=int(value[:-1])
        if 1<=n<=365: return ('minute',n*1440,1440)
    if value.isdigit():
        n=int(value)
        if 1<=n<=1440: return ('minute',n,max(i for i in NATIVE_INTERVALS if n%i==0))
    raise ValueError('Unsupported timeframe')

def bucket(t, unit, n):
    if unit=='minute': return t//(n*60)*(n*60)
    if unit=='week':
        offset=345600 # first Monday after Unix epoch
        return (t-offset)//(n*604800)*(n*604800)+offset
    d=datetime.fromtimestamp(t,timezone.utc)
    m=d.year*12+d.month-1
    m=m//n*n
    return int(datetime(m//12,m%12+1,1,tzinfo=timezone.utc).timestamp())

def aggregate(rows, unit, n, base):
    out=[]
    for r in rows:
        t=bucket(r['time'],unit,n)
        if out and out[-1]['time']==t:
            z=out[-1]; z['high']=max(z['high'],r['high']); z['low']=min(z['low'],r['low']); z['close']=r['close']; z['volume']+=r['volume']
        else: out.append(dict(r,time=t))
    # Do not present an incompletely covered first bucket as a full historical candle.
    if out and rows[0]['time']>out[0]['time']: out=out[1:]
    return out

@lru_cache(maxsize=64)
def kraken_raw(pair,base,slot):
    j=get('https://api.kraken.com/0/public/OHLC',{'pair':pair,'interval':base})
    if j.get('error'): raise ValueError('Kraken market unavailable')
    data=next(v for k,v in j['result'].items() if k!='last')
    return [row(x[0],x[1],x[2],x[3],x[4],x[6]) for x in data]

@app.get('/api/kraken')
def kraken(pair:str=Query(default='XBTUSD',min_length=1,max_length=30),interval:str=Query(default='60',max_length=8)):
    try:
        unit,n,base=timeframe(interval)
        if not pair.replace('/','').replace('-','').isalnum(): raise ValueError('Invalid symbol')
        data=kraken_raw(pair.upper(),base,int(time.time()//5))
        rows=data if (unit=='minute' and n==base) or (unit=='week' and n==1) else aggregate(data,unit,n,base)
        if len(rows)<2: raise ValueError('Insufficient history for this interval')
        frame(rows)
        return {'rows':rows,'kind':'ohlcv','label':f'Kraken {pair}','live':True,'updated':int(time.time()),'base_interval':base,'partial_last':True}
    except ValueError as e:raise HTTPException(400,str(e))
    except Exception as exc:
        logging.getLogger('uvicorn.error').warning('Kraken upstream: %s',safe_upstream_error(exc))
        raise HTTPException(502,'Kraken data temporarily unavailable')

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
                for t,o in zip(tokens,outcomes):out.append({'token':str(t),'condition':m.get('conditionId',''),'label':f"{m.get('question','Market')} — {o}"+(' [Closed]' if m.get('closed') else ''),'closed':bool(m.get('closed'))})
        return sorted(out,key=lambda item:item.get('closed',False))[:100]
    except Exception as e:raise HTTPException(502,str(e))

import re, logging
log=logging.getLogger('uvicorn.error')
def safe_upstream_error(exc):
    response=getattr(exc,'response',None)
    return 'HTTP '+str(response.status_code) if response is not None else type(exc).__name__

@lru_cache(maxsize=128)
def poly_market(token,slot):
    import json
    j=get('https://gamma-api.polymarket.com/markets',{'clob_token_ids':token,'limit':5})
    for m in j if isinstance(j,list) else []:
        ids=m.get('clobTokenIds') or []
        if isinstance(ids,str): ids=json.loads(ids)
        if token in list(map(str,ids)): return m
    return {}

def parse_poly_points(payload, now, token=None):
    """Parse Data API v2 points or token-filtered executions; preserve real timestamps."""
    result={}
    if not isinstance(payload,dict) or not isinstance(payload.get('data'),list):
        raise ValueError('Unexpected Data API v2 payload')
    for item in payload['data']:
        try:
            if token is not None and str(item.get('token_id'))!=token: continue
            p=float(item['price'])
            raw=item['timestamp']
            if isinstance(raw,str) and not raw.replace('.','',1).isdigit():
                ts=int(datetime.fromisoformat(raw.replace('Z','+00:00')).timestamp())
            else:
                ts=int(float(raw))
                if ts>10**12:ts//=1000
            if math.isfinite(p) and 0<=p<=1 and 0<ts<=now+60:result[ts]=p
        except (KeyError,ValueError,TypeError,OverflowError):continue
    return result

def parse_poly_trades(payload,now,token):
    # Preserve all executions, including multiple fills in the same second.
    if not isinstance(payload,dict) or not isinstance(payload.get('data'),list):
        raise ValueError('Unexpected trade payload')
    result=[]
    for item in reversed(payload['data']):
        try:
            if str(item.get('token_id'))!=token:continue
            raw=item['timestamp']
            if isinstance(raw,str) and not raw.replace('.','',1).isdigit():
                ts=datetime.fromisoformat(raw.replace('Z','+00:00')).timestamp()
            else:
                ts=float(raw)
                if ts>10**12:ts/=1000
            price=float(item['price'])
            if math.isfinite(ts) and math.isfinite(price) and 0<=price<=1 and 0<ts<=now+60:result.append((ts,price))
        except (KeyError,ValueError,TypeError,OverflowError):continue
    return sorted(result,key=lambda x:x[0])

def trade_candles(trades,unit,n):
    out=[]
    for ts,price in trades:
        b=bucket(int(ts),unit,n)
        if out and out[-1]['time']==b:
            r=out[-1];r['high']=max(r['high'],price);r['low']=min(r['low'],price);r['close']=price;r['trade_count']+=1
        else:out.append(dict(row(b,price,price,price,price,0),trade_count=1))
    return out[-5000:]

@lru_cache(maxsize=32)
def recent_poly_trades(token,condition,slot):
    if not condition:condition=poly_market(token,slot//30).get('conditionId','')
    if not re.fullmatch(r'0x[0-9a-fA-F]{64}',condition or ''):return []
    response=get('https://data-api.polymarket.com/v2/trades',{'condition':condition,'limit':500})
    return parse_poly_trades(response,int(time.time()),token)

@lru_cache(maxsize=32)
def poly_history(token,fidelity,condition,slot):
    now=int(time.time())
    bucket_seconds=max(60,min(86400,fidelity*60))
    days=1 if fidelity<=2 else 7 if fidelity<=15 else 15
    windows=[{'start':now-days*86400,'end':now,'bucket_seconds':bucket_seconds},
             {'interval':'max','bucket_seconds':max(600,bucket_seconds)}]
    if fidelity>=1440:windows.reverse()
    best={}; best_source='History unavailable'
    for params in windows:
        try:
            query=dict(params,token_id=token,limit=5000)
            points={}
            for _ in range(2):
                response=get('https://data-api.polymarket.com/v2/prices-history',query)
                points.update(parse_poly_points(response,now))
                cursor=(response.get('pagination') or {}).get('next_cursor')
                if not cursor or len(points)>=5000 or cursor==query.get('cursor'):break
                query['cursor']=cursor
            source='Polymarket Data API v2 history'
            if params.get('interval')=='max' and fidelity<10:source+=' (coarser historical samples)'
            if len(points)>=2:
                log.info('Polymarket v2 history OK: %s observations',len(points))
                return points,source
            if len(points)>len(best):best,best_source=points,source
        except Exception as exc:log.warning('Polymarket v2 history upstream: %s',safe_upstream_error(exc))
    # Current v2 trades endpoint; condition filter and token filter prevent mixing outcomes.
    try:
        if not condition:condition=poly_market(token,slot//10).get('conditionId','')
        if re.fullmatch(r'0x[0-9a-fA-F]{64}',condition or ''):
            response=get('https://data-api.polymarket.com/v2/trades',{'condition':condition,'limit':500})
            points=parse_poly_points(response,now,token)
            if len(points)>=2:
                log.info('Polymarket v2 trades OK: %s observations',len(points))
                return points,'Recent executed trades (Data API v2)'
            if len(points)>len(best):best,best_source=points,'Recent executed trades (Data API v2)'
    except Exception as exc:log.warning('Polymarket v2 trades upstream: %s',safe_upstream_error(exc))
    return best,best_source

@lru_cache(maxsize=64)
def poly_quote(token,slot):
    try:
        j=get('https://clob.polymarket.com/midpoint',{'token_id':token})
        p=float(j['mid'])
        if 0<=p<=1:return p,'midpoint'
    except Exception as exc:log.warning('Polymarket midpoint upstream: %s',safe_upstream_error(exc))
    try:
        j=get('https://clob.polymarket.com/last-trade-price',{'token_id':token})
        p=float(j['price'])
        if 0<=p<=1 and j.get('side'):return p,'last trade (time unavailable)'
    except Exception:pass
    return None,None

@app.get('/api/polymarket')
def poly(token:str=Query(min_length=1,max_length=100),fidelity:str=Query(default='60',max_length=8),condition:str=Query(default='',max_length=66)):
    if not token.isdigit():raise HTTPException(400,'Invalid outcome token')
    if condition and not re.fullmatch(r'0x[0-9a-fA-F]{64}',condition):raise HTTPException(400,'Invalid condition ID')
    try:
        unit,n,base=timeframe(fidelity)
    except ValueError as exc:raise HTTPException(400,str(exc))
    now=int(time.time())
    trades=[]
    try:trades=recent_poly_trades(token,condition,now//5)
    except Exception as exc:log.warning('Polymarket candle trades upstream: %s',safe_upstream_error(exc))
    rows=trade_candles(trades,unit,n)
    kind='poly_ohlc' if rows else 'observations'
    source='Recent executed trades · OHLC (limited trade window, no volume)'
    if not rows:
        resolution=min(n,1440) if unit=='minute' else 1440
        points,source=poly_history(token,resolution,condition,now//60)
        grouped={}
        for ts,p in sorted(points.items()):grouped[bucket(ts,unit,n)]=row(ts,p,p,p,p,0)
        rows=list(grouped.values())[-5000:]
    quote,quote_type=poly_quote(token,now//5)
    trade_time=int(trades[-1][0]) if trades else None
    if quote is None and trades:
        quote,quote_type=trades[-1][1],'last observed trade'
    if quote is None and not rows:
        try:
            import json
            m=poly_market(token,now//300)
            ids=m.get('clobTokenIds',[]);prices=m.get('outcomePrices',[])
            if isinstance(ids,str):ids=json.loads(ids)
            if isinstance(prices,str):prices=json.loads(prices)
            p=float(prices[list(map(str,ids)).index(token)])
            if 0<=p<=1:quote,quote_type=p,'Gamma snapshot (time unavailable)'
        except Exception:pass
    log.info('Polymarket chart result: %d %s; source=%s; quote=%s',len(rows),kind,source,quote_type or 'unavailable')
    return {'rows':rows,'kind':kind,'label':'Polymarket','history_source':source,
            'quote':quote,'quote_type':quote_type,'updated':now,'trade_time':trade_time,
            'live':quote_type=='midpoint','quote_available':quote is not None,
            'notice':None if len(rows)>=2 else 'Limited history at this interval; try another timeframe.'}

@app.get('/api/ibkr')
def ibkr(conid:int,period:str='1m',bar:str='1h'):
    base=os.getenv('IBKR_GATEWAY_URL');
    if not base:raise HTTPException(503,'Interactive Brokers is not connected yet. Configure its authenticated gateway first.')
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
        if os.getenv('MARKETLAB_PUBLIC') == '1' and (req.simulate or len(req.rows)>5000):
            raise ValueError('Public mode supports indicator calculations on up to 5000 rows, not strategy execution')
        d=frame(req.rows,allow_zero=req.kind in ('observations','poly_ohlc') and not req.simulate); env=indicators(d,[{'name':i.name,'expr':i.expr} for i in req.specs]); out={'indicators':{k:clean(v) for k,v in env.items()}}
        if req.simulate:
            if req.kind!='ohlcv':raise ValueError('Sampled price history cannot support this OHLC execution simulator')
            out.update(backtest(d,env,req.entry,req.exit,req.capital,req.fee_bps,req.slip_bps,req.annual_bars))
        return out
    except (ValueError,TypeError,SyntaxError,KeyError,OverflowError,ZeroDivisionError) as e:raise HTTPException(400,str(e))
@app.on_event('startup')
def public_feed_smoke_test():
    if os.getenv('MARKETLAB_PUBLIC')!='1':return
    def check():
        try:
            result=kraken('XBTUSD','60')
            log.info('FEED CHECK Kraken BTC/USD 1h: %d real candles',len(result['rows']))
        except Exception as exc:log.warning('FEED CHECK Kraken failed: %s',safe_upstream_error(exc))
        # The public outcome reported by the user; check exactly this historical series.
        try:
            token='48425250338960846020838731645894417726981557454206183205779396320943832054534'
            condition='0x8771fe78b111e770a6d61cb3957a9667b05e06dc8fb357564be69f2d732f09fe'
            result=poly(token,'1D',condition)
            log.info('FEED CHECK Polymarket requested market 1D: %d real observations; %s; quote=%s',len(result['rows']),result['history_source'],result['quote_type'])
        except Exception as exc:log.warning('FEED CHECK Polymarket requested market failed: %s',safe_upstream_error(exc))
        try:
            import json
            markets=get('https://gamma-api.polymarket.com/markets',{'active':'true','closed':'false','limit':5,'order':'volume24hr','ascending':'false'})
            for market in markets if isinstance(markets,list) else []:
                ids=market.get('clobTokenIds') or []
                if isinstance(ids,str):ids=json.loads(ids)
                if not ids:continue
                result=poly(str(ids[0]),'60',str(market.get('conditionId') or ''))
                log.info('FEED CHECK Polymarket active market 1h: %d real observations; %s; quote=%s',len(result['rows']),result['history_source'],result['quote_type'])
                if len(result['rows'])>=2:break
        except Exception as exc:log.warning('FEED CHECK Polymarket active market failed: %s',safe_upstream_error(exc))
    threading.Thread(target=check,daemon=True,name='public-feed-check').start()

app.mount('/',StaticFiles(directory=Path(__file__).parent/'static',html=True),name='static')
