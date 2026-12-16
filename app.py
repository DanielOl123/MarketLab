import os, math, random, time
from pathlib import Path
from datetime import datetime, timezone
from functools import lru_cache
import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from engine import frame,indicators,clean,backtest

app=FastAPI(title='MarketLab',version='0.9.23')

import base64, binascii, secrets, threading
from collections import deque, OrderedDict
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

@lru_cache(maxsize=3)
def kraken_pairs(slot):
    data=get('https://api.kraken.com/0/public/AssetPairs')
    if data.get('error'):raise ValueError('Kraken markets unavailable')
    pairs=[]
    for key,item in data['result'].items():
        symbol=item.get('wsname') or ''
        if item.get('status') not in (None,'online') or '/' not in symbol:continue
        base,quote=symbol.split('/',1)
        pairs.append({'id':item.get('altname') or key,'label':symbol.replace('XBT','BTC'),
                      'ticker_key':key,'base_unit':base,'quote_unit':quote})
    return pairs

@app.get('/api/kraken/search')
def kraken_search(q: str = Query(min_length=1,max_length=100)):
    try:
        pairs=kraken_pairs(int(time.time()//300))
        normalize=lambda v: ''.join(c for c in v.upper().replace('XBT','BTC') if c.isalnum())
        term=normalize(q)
        if not term:return []
        matches=[p for p in pairs if term in normalize(p['label']) or term in normalize(p['id'])]
        matches=sorted(matches,key=lambda p:(p['quote_unit']!='USDC',normalize(p['label'])!=term,not normalize(p['label']).startswith(term),p['label']))[:80]
        try:
            prices,rates=kraken_price_context(int(time.time()//5))
        except Exception:
            prices,rates={},{}
        return sorted([kraken_result(p,prices,rates) for p in matches],key=lambda p:(p['quote_unit']!='USDC',normalize(p['label'])!=term,-(p['volume24h'] or 0),p['label']))[:30]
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

def finite_price(value, maximum=None):
    try:
        p=float(value)
        return p if math.isfinite(p) and p>=0 and (maximum is None or p<=maximum) else None
    except (ValueError,TypeError,OverflowError):return None

def ticker_price(ticker):
    try:return finite_price(ticker['c'][0])
    except (KeyError,IndexError,TypeError):return None

@lru_cache(maxsize=4)
def kraken_tickers(slot):
    data=get('https://api.kraken.com/0/public/Ticker')
    if data.get('error'):raise ValueError('Kraken tickers unavailable')
    return data['result']

def outcome_prices(m):
    import json
    try:
        raw=m.get('outcomePrices') or []
        if isinstance(raw,str):raw=json.loads(raw)
        return [finite_price(p,1) for p in raw] if isinstance(raw,list) else []
    except (ValueError,TypeError):return []

def usdc_rates(pairs,tickers):
    """Use actual Kraken spot prices, direct USDC first, then up to two liquid intermediates."""
    edges=[]
    for p in pairs:
        v=tickers.get(p['ticker_key']) or tickers.get(p['id']) or {}
        price=ticker_price(v)
        if not price or not math.isfinite(price):continue
        b,q=p['base_unit'],p['quote_unit']
        if b==q:continue
        edges.append((b,q,price))
        edges.append((q,b,1/price))
    rates={'USDC':1.}
    for b,q,p in edges:
        if q=='USDC' and b not in rates:rates[b]=p
    # Prefer directly quoted conversions; never assume a stablecoin peg.
    intermediates=('USD','USDT','EUR','XBT','ETH','GBP')
    for _ in range(2):
        before=dict(rates)
        for anchor in intermediates:
            if anchor not in before:continue
            for b,q,p in edges:
                if q==anchor and b not in rates:rates[b]=p*before[anchor]
        if len(before)==len(rates):break
    return rates

@lru_cache(maxsize=4)
def kraken_price_context(slot):
    pairs=kraken_pairs(int(time.time()//300))
    tickers=kraken_tickers(slot)
    return tickers,usdc_rates(pairs,tickers)

def kraken_result(p,tickers,rates):
    tick=tickers.get(p['ticker_key']) or tickers.get(p['id']) or {}
    native=ticker_price(tick)
    rate=rates.get(p['quote_unit'])
    price=finite_price(native*rate) if native is not None and rate is not None else None
    turnover=None
    try:
        if rate is not None:turnover=finite_price(float(tick['v'][1])*float(tick['p'][1])*rate)
    except (KeyError,IndexError,ValueError,TypeError,OverflowError):pass
    return {**p,'price':price,'native_price':native,'price_unit':'USDC',
            'price_type':'Last trade (USDC equivalent)' if p['quote_unit']!='USDC' else 'Last trade',
            'volume24h':turnover,'volume_unit':'USDC'}

def rank_native_usdc(pairs,tickers,rates):
    ranked=[kraken_result(p,tickers,rates) for p in pairs if p['quote_unit']=='USDC']
    ranked=[p for p in ranked if p['volume24h'] is not None and p['volume24h']>0]
    return sorted(ranked,key=lambda p:p['volume24h'],reverse=True)

@lru_cache(maxsize=4)
def kraken_ranked(slot):
    pairs=kraken_pairs(int(time.time()//300))
    tickers,rates=kraken_price_context(slot)
    return rank_native_usdc(pairs,tickers,rates)[:30]

@app.get('/api/kraken/popular')
def popular_kraken():
    try:return kraken_ranked(int(time.time()//5))[:20]
    except Exception as exc:
        log.warning('Kraken popular markets: %s',safe_upstream_error(exc))
        raise HTTPException(502,'Unable to rank Kraken USDC markets by 24h turnover')

@app.get('/api/kraken/top')
def top_kraken():
    result=popular_kraken()
    if not result:raise HTTPException(502,'No ranked Kraken market available')
    return result[0]

def poly_event_url(m,event=None):
    # Use the actual Gamma event slug, not a guessed title or token ID.
    events=m.get('events') or []
    candidates=([event] if isinstance(event,dict) else [])+([e for e in events if isinstance(e,dict)] if isinstance(events,list) else [])
    for e in candidates:
        slug=e.get('slug')
        if isinstance(slug,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,299}',slug):
            return 'https://polymarket.com/event/'+slug
    return None

@lru_cache(maxsize=4)
def polymarket_ranked(slot):
    import json
    markets=get('https://gamma-api.polymarket.com/markets',{'active':'true','closed':'false','limit':30,'order':'volume24hr','ascending':'false'})
    ranked=[]
    for m in markets if isinstance(markets,list) else []:
        if m.get('closed') or m.get('active') is False or m.get('acceptingOrders') is False:continue
        try:
            tokens=m.get('clobTokenIds') or [];outcomes=m.get('outcomes') or []
            if isinstance(tokens,str):tokens=json.loads(tokens)
            if isinstance(outcomes,str):outcomes=json.loads(outcomes)
            if not tokens or len(tokens)!=len(outcomes):continue
            vol=float(m.get('volume24hr') or m.get('volume_24hr') or 0)
            if not math.isfinite(vol) or vol<=0:continue
            prices=outcome_prices(m)
            indexes=sorted(range(len(outcomes)),key=lambda i:str(outcomes[i]).lower()!='yes')
            results=[{'id':str(tokens[i]),'condition':str(m.get('conditionId') or ''),
                      'label':str(m.get('question','Market'))+' — '+str(outcomes[i]),
                      'price':prices[i] if i<len(prices) else None,'price_type':'Gamma outcome price','market_url':poly_event_url(m),
                      'volume24h':vol,'volume_unit':'USD'} for i in indexes]
            ranked.append((vol,results))
        except (ValueError,TypeError,IndexError):continue
    return [result for _,group in sorted(ranked,key=lambda x:x[0],reverse=True)[:15] for result in group]

@app.get('/api/polymarket/popular')
def popular_poly():
    try:return polymarket_ranked(int(time.time()//30))
    except Exception as exc:
        log.warning('Polymarket popular markets: %s',safe_upstream_error(exc))
        raise HTTPException(502,'Unable to rank active Polymarket contracts')

@app.get('/api/polymarket/top')
def top_poly():
    result=popular_poly()
    if not result:raise HTTPException(502,'No ranked active contract')
    return result[0]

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
            z=out[-1]; z['high']=max(z['high'],r['high']); z['low']=min(z['low'],r['low']); z['close']=r['close']; z['volume']+=r['volume']; z['turnover']=z.get('turnover',0)+r.get('turnover',0)
        else: out.append(dict(r,time=t))
    # Do not present an incompletely covered first bucket as a full historical candle.
    if out and rows[0]['time']>out[0]['time']: out=out[1:]
    return out

@lru_cache(maxsize=64)
def kraken_raw(pair,base,slot):
    j=get('https://api.kraken.com/0/public/OHLC',{'pair':pair,'interval':base})
    if j.get('error'): raise ValueError('Kraken market unavailable')
    data=next(v for k,v in j['result'].items() if k!='last')
    return [dict(row(x[0],x[1],x[2],x[3],x[4],x[6]),turnover=float(x[5])*float(x[6])) for x in data]

@app.get('/api/kraken')
def kraken(pair:str=Query(default='XBTUSD',min_length=1,max_length=30),interval:str=Query(default='60',max_length=8)):
    try:
        unit,n,base=timeframe(interval)
        if not pair.replace('/','').replace('-','').isalnum(): raise ValueError('Invalid symbol')
        data=kraken_raw(pair.upper(),base,int(time.time()//5))
        rows=data if (unit=='minute' and n==base) or (unit=='week' and n==1) else aggregate(data,unit,n,base)
        if len(rows)<2: raise ValueError('Insufficient history for this interval')
        frame(rows)
        meta={}
        try:
            key=pair.upper().replace('/','').replace('-','')
            p=next((x for x in kraken_pairs(int(time.time()//300)) if key in (x['id'].upper(),x['ticker_key'].upper(),x['label'].upper().replace('/',''))),None)
            if p:
                meta={'price_unit':p['quote_unit'],'volume_unit':p['base_unit'],'turnover_unit':p['quote_unit']}
                try:
                    tickers,rates=kraken_price_context(int(time.time()//5))
                    rate=rates.get(p['quote_unit'])
                    if rate is not None:meta['price_usdc']=finite_price(rows[-1]['close']*rate)
                except Exception:pass
                if p['quote_unit']=='USDC':meta['price_usdc']=rows[-1]['close']
        except Exception:pass
        return {'rows':rows,'kind':'ohlcv','label':f'Kraken {pair}','live':True,'updated':int(time.time()),'base_interval':base,'partial_last':True,'volume_unit':'base asset','turnover_unit':'quote asset',**meta}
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
                prices=outcome_prices(m)
                for i,(token,o) in enumerate(zip(tokens,outcomes)):
                    out.append({'token':str(token),'condition':m.get('conditionId',''),'label':f"{m.get('question','Market')} — {o}"+(' [Closed]' if m.get('closed') else ''),'closed':bool(m.get('closed')),'price':prices[i] if i<len(prices) else None,'price_type':'Gamma outcome price','market_url':poly_event_url(m,event)})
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

@app.get('/api/polymarket/market-link')
def poly_market_link(token:str=Query(min_length=1,max_length=100)):
    if not token.isdigit():raise HTTPException(400,'Invalid outcome token')
    try:return {'market_url':poly_event_url(poly_market(token,int(time.time()//300)))}
    except Exception as exc:
        log.info('Polymarket event link: %s',safe_upstream_error(exc))
        return {'market_url':None}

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
            size=None
            try:
                v=float(item.get('size'))
                if math.isfinite(v) and v>0:size=v
            except (TypeError,ValueError,OverflowError):pass
            side=str(item.get('side') or '').upper()
            if math.isfinite(ts) and math.isfinite(price) and 0<=price<=1 and 0<ts<=now+60:result.append((ts,price,size,side if side in ('BUY','SELL') else None))
        except (KeyError,ValueError,TypeError,OverflowError):continue
    return sorted(result,key=lambda x:x[0])

def trade_candles(trades,unit,n):
    out=[]
    for trade in trades:
        ts,price,size,side=trade
        b=bucket(int(ts),unit,n)
        if out and out[-1]['time']==b:
            r=out[-1];r['high']=max(r['high'],price);r['low']=min(r['low'],price);r['close']=price;r['trade_count']+=1
        else:
            r=dict(row(b,price,price,price,price,0),trade_count=1,volume_complete=True,side_complete=True,turnover=0.,delta=0.)
            out.append(r)
        if size is None:
            r['volume_complete']=False;r['side_complete']=False
        else:
            r['volume']+=size;r['turnover']+=size*price
            if side in ('BUY','SELL'):r['delta']+=size if side=='BUY' else -size
            else:r['side_complete']=False
    for r in out:
        if not r['volume_complete']:r['volume']=0.;r['turnover']=None
        if not r['side_complete']:r['delta']=None
    return out[-5000:]

# Shared bounded archive: recent page refreshed every 5 s; one older page per
# request at most every 5 s. Preserve provider cursor and individual execution identity.
_poly_archives=OrderedDict()
_poly_archive_lock=threading.Lock()
_POLY_MAX_RECORDS=25000
_POLY_MAX_PAGES=50

def trade_page(payload,token):
    import json,hashlib
    result=[]
    for item in reversed(payload.get('data',[])):
        parsed=parse_poly_trades({'data':[item]},int(time.time()),token)
        if not parsed:continue
        seq=item.get('sequence_id')
        if seq is None:seq=item.get('id')
        key='seq:'+str(seq) if seq is not None else hashlib.sha256(json.dumps(item,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
        result.append((key,*parsed[0]))
    return result

def archive_state(token,condition):
    key=(token,condition)
    with _poly_archive_lock:
        if key not in _poly_archives:
            _poly_archives[key]={'lock':threading.Lock(),'records':{},'cursor':None,'started':False,'done':False,'pages':0,'next_at':0,'latest_slot':-1,'error':False}
        _poly_archives.move_to_end(key)
        while len(_poly_archives)>6:_poly_archives.popitem(last=False)
        return _poly_archives[key]

def next_cursor(payload):
    return (payload.get('pagination') or {}).get('next_cursor') or payload.get('next_cursor')

def archive_snapshot(state):
    items=sorted(state['records'].values(),key=lambda x:x[0])
    return items,{'pages':state['pages'],'trades':len(items),'complete':state['done'],'limit':state['pages']>=_POLY_MAX_PAGES or len(items)>=_POLY_MAX_RECORDS,'error':state['error']}

def recent_poly_trades(token,condition,slot):
    if not condition:condition=poly_market(token,slot//30).get('conditionId','')
    if not re.fullmatch(r'0x[0-9a-fA-F]{64}',condition or ''):return [],{}
    state=archive_state(token,condition)
    with state['lock']:
        if state['latest_slot']!=slot:
            try:
                response=get('https://data-api.polymarket.com/v2/trades',{'condition':condition,'limit':500,'taker_only':'true'})
                for k,*trade in trade_page(response,token):state['records'][k]=tuple(trade)
                state['latest_slot']=slot
                if not state['started']:
                    state.update(started=True,cursor=next_cursor(response),pages=1,done=not next_cursor(response),next_at=time.monotonic()+2)
            except Exception as exc:
                log.warning('Polymarket live trades: %s',safe_upstream_error(exc))
                if not state['records']:raise
        if state['started'] and state['cursor'] and not state['done'] and state['pages']<_POLY_MAX_PAGES and len(state['records'])<_POLY_MAX_RECORDS and time.monotonic()>=state['next_at']:
            state['next_at']=time.monotonic()+5
            try:
                previous=state['cursor']
                payload=get('https://data-api.polymarket.com/v2/trades',{'condition':condition,'limit':500,'taker_only':'true','cursor':previous})
                for k,*trade in trade_page(payload,token):state['records'][k]=tuple(trade)
                state['pages']+=1
                cursor=next_cursor(payload)
                state['cursor']=cursor
                state['done']=not cursor
                if cursor==previous:state['error']=True;state['next_at']=time.monotonic()+60
                else:state['error']=False
            except Exception as exc:
                state['error']=True;state['next_at']=time.monotonic()+30
                log.warning('Polymarket older trades: %s',safe_upstream_error(exc))
        if len(state['records'])>_POLY_MAX_RECORDS:
            remove=sorted(state['records'],key=lambda k:state['records'][k][0])[:len(state['records'])-_POLY_MAX_RECORDS]
            for k in remove:del state['records'][k]
        return archive_snapshot(state)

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
            response=get('https://data-api.polymarket.com/v2/trades',{'condition':condition,'limit':500,'taker_only':'true'})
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
    trades=[];archive={}
    try:trades,archive=recent_poly_trades(token,condition,now//5)
    except Exception as exc:log.warning('Polymarket candle trades upstream: %s',safe_upstream_error(exc))
    rows=trade_candles(trades,unit,n)
    volume_ok=bool(rows) and all(r['volume_complete'] for r in rows)
    kind=('poly_ohlcv' if volume_ok else 'poly_ohlc') if rows else 'observations'
    source='Executed taker fills · '+('OHLCV · shares' if volume_ok else 'OHLC · volume incomplete')
    if rows:rows[0]['partial_history']=not archive.get('complete',False) or bool(archive.get('limit'))
    log.info('POLY VOLUME CHECK: candles=%d complete=%s sized_trades=%d signed_trades=%d shares=%g',len(rows),volume_ok,sum(x[2] is not None for x in trades),sum(x[2] is not None and x[3] is not None for x in trades),sum(x[2] or 0 for x in trades))
    if not rows:
        resolution=min(n,1440) if unit=='minute' else 1440
        points,source=poly_history(token,resolution,condition,now//60)
        grouped={}
        for ts,p in sorted(points.items()):grouped[bucket(ts,unit,n)]=row(ts,p,p,p,p,0)
        rows=list(grouped.values())[-5000:]
    quote,quote_type=poly_quote(token,now//5)
    quote_time=int(time.time()) if quote_type=='midpoint' and quote is not None else None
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
    log.info('Polymarket chart result: %d %s; archive pages=%s trades=%s complete=%s; quote=%s',len(rows),kind,archive.get('pages'),archive.get('trades'),archive.get('complete'),quote_type or 'unavailable')
    return {'rows':rows,'kind':kind,'label':'Polymarket','history_source':source,
            'volume_unit':'shares' if kind=='poly_ohlcv' else None,'turnover_unit':'USDC' if kind=='poly_ohlcv' else None,'quote':quote,'quote_type':quote_type,'quote_time':quote_time,'quote_bucket':bucket(quote_time,unit,n) if quote_time is not None else None,'updated':now,'trade_time':trade_time,'archive':archive,'first_trade_time':int(trades[0][0]) if trades else None,'bar_seconds':n*60 if unit=='minute' else n*604800 if unit=='week' else n*2629746,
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
        d=frame(req.rows,allow_zero=req.kind in ('observations','poly_ohlc','poly_ohlcv') and not req.simulate); env=indicators(d,[{'name':i.name,'expr':i.expr} for i in req.specs]); out={'indicators':{k:clean(v) for k,v in env.items()}}
        if req.simulate:
            if req.kind!='ohlcv':raise ValueError('Sampled price history cannot support this OHLC execution simulator')
            out.update(backtest(d,env,req.entry,req.exit,req.capital,req.fee_bps,req.slip_bps,req.annual_bars))
        return out
    except (ValueError,TypeError,SyntaxError,KeyError,OverflowError,ZeroDivisionError) as e:raise HTTPException(400,str(e))
class IndicatorGroup(BaseModel):
    key:str=Field(max_length=60)
    specs:list[Indicator]=Field(max_length=8)
    active:bool=False

class IndicatorScan(BaseModel):
    rows:list[dict]=Field(max_length=5000)
    groups:list[IndicatorGroup]=Field(max_length=64)
    kind:str='ohlcv'
    interval:str=Field(default='60',max_length=8)

@app.post('/api/indicator-scan')
def indicator_scan(req:IndicatorScan):
    from engine import indicator_available
    try:
        if req.kind not in ('ohlcv','poly_ohlc','poly_ohlcv','observations'):raise ValueError('Unknown data kind')
        if sum(len(g.specs) for g in req.groups)>128:raise ValueError('Too many formula series')
        unit,n,_=timeframe(req.interval)
        seconds=n*60 if unit=='minute' else n*604800 if unit=='week' else n*2629746
        d=frame(req.rows,allow_zero=req.kind!='ohlcv')
        available=[];values={};context={};pending=list(req.groups)
        # Resolve references to other active, available indicators as well as local formula outputs.
        for _ in range(4):
            deferred=[];progress=False
            for g in pending:
                if not g.specs:continue
                try:
                    specs=[{'name':i.name,'expr':i.expr} for i in g.specs]
                    result=indicator_available(d,specs,req.kind,seconds,context)
                    if result is None:continue
                    available.append(g.key);progress=True
                    if g.active:
                        context.update(result)
                        values.update({k:clean(v) for k,v in result.items()})
                except ValueError as exc:
                    if 'Unsupported expression' in str(exc):deferred.append(g)
                except (TypeError,SyntaxError,KeyError,OverflowError,ZeroDivisionError,AttributeError,IndexError):
                    continue
            if not deferred or not progress:break
            pending=deferred
        return {'available':available,'indicators':values}
    except (ValueError,TypeError,KeyError,OverflowError) as exc:raise HTTPException(400,str(exc))

# Read-only Order Flow scanner. No order placement or credentials.
from concurrent.futures import ThreadPoolExecutor, as_completed
_flow_lock=threading.Lock()
_flow_cache={}
_FLOW_CONDITIONS=12

def flow_timestamp(value):
    try:
        try:ts=float(value)
        except (ValueError,TypeError):ts=datetime.fromisoformat(str(value).replace('Z','+00:00')).timestamp()
        if ts>1e12:ts/=1000
        return ts if math.isfinite(ts) and ts>0 else None
    except (ValueError,TypeError,OverflowError):return None

def flow_trade_summary(items,token,start,end):
    buy=sell=0.; count=0
    for item in items:
        if str(item.get('asset') or item.get('token_id'))!=token:continue
        ts=flow_timestamp(item.get('timestamp'))
        if ts is None:raise ValueError('Missing trade timestamp')
        if not start<=ts<=end:continue
        size=finite_price(item.get('size'));side=str(item.get('side') or '').upper()
        if size is None or size<=0 or side not in ('BUY','SELL'):raise ValueError('Incomplete taker trade size or side')
        if side=='BUY':buy+=size
        else:sell+=size
        count+=1
    total=buy+sell
    return {'buy':buy,'sell':sell,'cvd':buy-sell,'cvd_ratio':(buy-sell)/total if total else None,'trades':count,'trade_volume':total}

def flow_book_summary(book,token,condition,levels,now):
    if not isinstance(book,dict) or str(book.get('asset_id'))!=token or str(book.get('market','')).lower()!=condition.lower():raise ValueError('Unexpected order book identity')
    def side(name,reverse):
        rows={}
        for entry in book.get(name,[]):
            p=finite_price(entry.get('price'),1);s=finite_price(entry.get('size'))
            if p is None or s is None:raise ValueError('Invalid order book level')
            if s>0:rows[p]=rows.get(p,0)+s
        return sorted(rows.items(),reverse=reverse)[:levels]
    bids,asks=side('bids',True),side('asks',False)
    if not bids or not asks or bids[0][0]>=asks[0][0]:raise ValueError('Missing or crossed two-sided book')
    b=sum(x[1] for x in bids);s=sum(x[1] for x in asks)
    stamp=flow_timestamp(book.get('timestamp'))
    if stamp is None or stamp>now+5 or now-stamp>120:raise ValueError('Stale or undated order book')
    return {'bid':bids[0][0],'ask':asks[0][0],'bid_size':bids[0][1],'ask_size':asks[0][1],'bid_depth':b,'ask_depth':s,'obi':(b-s)/(b+s),'spread':asks[0][0]-bids[0][0],'book_time':stamp}

def flow_trade_window(condition,window,end):
    # Documented public Data API: taker-only trade side, asset, size, timestamp.
    start=end-window; items=[];limit=1000
    try:
        for i in range(3):
            page=get('https://data-api.polymarket.com/trades',{'market':condition,'takerOnly':'true','start':start,'end':end,'limit':limit,'offset':i*limit})
            if not isinstance(page,list):raise ValueError('Unexpected Data API trade response')
            if any(str(x.get('conditionId','')).lower()!=condition.lower() for x in page):raise ValueError('Unexpected trade market')
            items.extend(page)
            if len(page)<limit:return items,'Data API taker trades'
        raise ValueError('Trade window exceeds free scan limit')
    except Exception as first:
        # Existing v2 feed uses cursor pagination. Do not treat a truncated window as complete.
        items=[];cursor=None;seen=set()
        for i in range(3):
            params={'condition':condition,'limit':500,'taker_only':'true'}
            if cursor:params['cursor']=cursor
            page=get('https://data-api.polymarket.com/v2/trades',params)
            raw=page.get('data') if isinstance(page,dict) else None
            if not isinstance(raw,list):raise ValueError('Unexpected v2 trade response') from first
            stamps=[flow_timestamp(x.get('timestamp')) for x in raw]
            if any(x is None for x in stamps):raise ValueError('Undated trade feed')
            for item in raw:
                identity=item.get('sequence_id')
                if identity is None:identity=item.get('id')
                if identity is not None:
                    k=str(identity)
                    if k in seen:continue
                    seen.add(k)
                items.append(item)
            nxt=next_cursor(page)
            if not nxt or (stamps and min(stamps)<start):return items,'Data API v2 taker trades'
            if nxt==cursor:break
            cursor=nxt
        raise ValueError('Trade window exceeds free scan limit') from first

def flow_condition(group,window,levels):
    condition=group[0]['condition'];end=int(time.time())
    items,source=flow_trade_window(condition,window,end)
    rows=[];skipped=0
    for m in group:
        try:
            token=m['id'];stats=flow_trade_summary(items,token,end-window,end)
            if stats['cvd_ratio'] is None:raise ValueError('No signed trades in window')
            book=get('https://clob.polymarket.com/book',{'token_id':token})
            now=time.time();depth=flow_book_summary(book,token,condition,levels,now)
            if now-end>45:raise ValueError('Trade and book observations too far apart')
            rows.append({**m,**stats,**depth,'time':int(now),'trade_end':end,'trade_source':source})
        except Exception as exc:
            skipped+=1
            log.info('ORDER FLOW token skipped: %s',safe_upstream_error(exc))
    return rows,skipped

def flow_collect(window,levels,token='',condition=''):
    # One shared cached scan at a time, bounded upstream concurrency and requests.
    key=(window,levels,token,condition)
    with _flow_lock:
        cached=_flow_cache.get(key)
        if cached and time.monotonic()-cached[0]<25:return cached[1]
        if token:
            groups=[[{'id':token,'condition':condition,'label':'Selected outcome'}]]
        else:
            grouped={}
            for m in polymarket_ranked(int(time.time()//30)):
                if not str(m.get('id','')).isdigit() or not re.fullmatch(r'0x[0-9a-fA-F]{64}',m.get('condition','')):continue
                grouped.setdefault(m['condition'],[]).append(m)
            groups=list(grouped.values())[:_FLOW_CONDITIONS]
        rows=[];skipped=0
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs={pool.submit(flow_condition,g,window,levels):len(g) for g in groups}
            for job in as_completed(jobs):
                try:
                    valid,missing=job.result();rows.extend(valid);skipped+=missing
                except Exception as exc:
                    skipped+=jobs[job];log.info('ORDER FLOW condition skipped: %s',safe_upstream_error(exc))
        result={'rows':rows,'checked':sum(map(len,groups)),'skipped':skipped,'window':window,'levels':levels,'updated':int(time.time())}
        _flow_cache[key]=(time.monotonic(),result)
        while len(_flow_cache)>12:del _flow_cache[next(iter(_flow_cache))]
        log.info('ORDER FLOW CHECK: checked=%d valid=%d skipped=%d',result['checked'],len(rows),skipped)
        return result

@app.get('/api/strategies/order-flow')
def strategy_order_flow(window:int=Query(default=900,ge=60,le=1800),levels:int=Query(default=5,ge=1,le=20),token:str=Query(default='',max_length=100),condition:str=Query(default='',max_length=66)):
    if (token or condition) and (not token.isdigit() or not re.fullmatch(r'0x[0-9a-fA-F]{64}',condition)):raise HTTPException(400,'Invalid outcome or condition')
    try:return flow_collect(window,levels,token,condition)
    except Exception as exc:
        log.warning('ORDER FLOW scan failed: %s',safe_upstream_error(exc))
        raise HTTPException(502,'Order Flow data temporarily unavailable')

_FLOW_EXPIRY_SECONDS=72*3600
_FLOW_VOLUME_MIN=10000
_FLOW_PAGE_SIZE=40
_flow_page_cache={}
_flow_page_lock=threading.Lock()

def flow_market_volume(m):
    return finite_price(m.get('volume24hr',m.get('volume_24hr')))

def flow_end_date(m):
    # Scheduled Gamma market end, not a guarantee of actual resolution time.
    for field in ('endDate','endDateIso'):
        value=m.get(field)
        if not isinstance(value,str) or not value.strip():continue
        try:
            d=datetime.fromisoformat(value.strip().replace('Z','+00:00'))
            if d.tzinfo is None:
                from datetime import timezone
                d=d.replace(tzinfo=timezone.utc)
            return d.timestamp(),value.strip()
        except (ValueError,TypeError,OverflowError,OSError):continue
    return None,None

def flow_market_page(cursor='',anchor=0,expiry_hours=72,volume_min=_FLOW_VOLUME_MIN):
    import json
    anchor=anchor or int(time.time())
    cutoff=anchor+expiry_hours*3600
    params={'closed':'false','order':'endDate','ascending':'true','limit':_FLOW_PAGE_SIZE,
            'end_date_min':datetime.fromtimestamp(anchor,timezone.utc).isoformat(),
            'end_date_max':datetime.fromtimestamp(cutoff,timezone.utc).isoformat()}
    if cursor:params['after_cursor']=cursor
    payload=get('https://gamma-api.polymarket.com/markets/keyset',params)
    if not isinstance(payload,dict) or not isinstance(payload.get('markets'),list):raise ValueError('Unexpected market list')
    markets=payload['markets']
    outcomes=[];conditions=set();invalid=0
    for m in markets:
        if m.get('active') is not True or m.get('closed') or m.get('acceptingOrders') is False:continue
        end_time,end_date=flow_end_date(m)
        if end_time is None or not anchor<end_time<=cutoff:continue
        vol=flow_market_volume(m)
        if vol is None or vol<volume_min:continue
        condition=str(m.get('conditionId') or '')
        try:
            tokens=m.get('clobTokenIds') or [];labels=m.get('outcomes') or []
            if isinstance(tokens,str):tokens=json.loads(tokens)
            if isinstance(labels,str):labels=json.loads(labels)
            if not re.fullmatch(r'0x[0-9a-fA-F]{64}',condition) or not tokens or len(tokens)!=len(labels) or not all(str(x).isdigit() for x in tokens):raise ValueError('Invalid outcome list')
            prices=outcome_prices(m);conditions.add(condition)
            outcomes.extend({'id':str(token),'condition':condition,'label':str(m.get('question','Market'))+' — '+str(labels[i]),'price':prices[i] if i<len(prices) else None,'volume24h':vol,'volume_unit':'USD','end_time':end_time,'end_date':end_date,'market_url':poly_event_url(m)} for i,token in enumerate(tokens))
        except (ValueError,TypeError,IndexError):invalid+=1
    nxt=payload.get('next_cursor') or ''
    if nxt and (not isinstance(nxt,str) or nxt==cursor):raise ValueError('Invalid market pagination cursor')
    # Follow the API cursor to exhaustion; never stop early on low volume in expiry order.
    return outcomes,nxt,len(conditions),invalid

def flow_batch_books(outcomes,levels):
    books={};unavailable=0
    for i in range(0,len(outcomes),80):
        chunk=outcomes[i:i+80]
        try:
            response=requests.post('https://clob.polymarket.com/books',json=[{'token_id':m['id']} for m in chunk],timeout=(4,9),headers={'Accept':'application/json','User-Agent':'MarketLab/0.9'})
            response.raise_for_status();payload=response.json()
            if not isinstance(payload,list):raise ValueError('Unexpected batch books response')
            lookup={str(b.get('asset_id')):b for b in payload if isinstance(b,dict)}
            for m in chunk:
                try:books[m['id']]=flow_book_summary(lookup.get(m['id']),m['id'],m['condition'],levels,time.time())
                except (ValueError,TypeError,KeyError):unavailable+=1
        except Exception as exc:
            unavailable+=len(chunk);log.warning('ORDER FLOW batch books: %s',safe_upstream_error(exc))
    return books,unavailable

def flow_candidate_group(group,window,books,threshold):
    end=int(time.time());condition=group[0]['condition']
    items,source=flow_trade_window(condition,window,end)
    rows=[];missing=0
    for m in group:
        try:
            stats=flow_trade_summary(items,m['id'],end-window,end)
            depth=books[m['id']];now=time.time()
            if stats['cvd_ratio'] is None:continue
            if now-depth['book_time']>120 or abs(depth['book_time']-end)>120:raise ValueError('Book and trade times too far apart')
            rows.append({**m,**stats,**depth,'time':int(now),'trade_end':end,'trade_source':source})
        except (ValueError,TypeError,KeyError):missing+=1
    return rows,missing


# Volume Breakout uses configurable closed time buckets, with actual executions only.
_BREAKOUT_WINDOW=900
_BREAKOUT_BASELINE=20
_BREAKOUT_PAGES=20

def breakout_trade_history(condition,start):
    """Read v2 taker executions through the complete baseline; fail closed at the cap."""
    items=[];seen=set();cursor=None
    for _ in range(_BREAKOUT_PAGES):
        params={'condition':condition,'limit':500,'taker_only':'true'}
        if cursor:params['cursor']=cursor
        payload=get('https://data-api.polymarket.com/v2/trades',params)
        raw=payload.get('data') if isinstance(payload,dict) else None
        if not isinstance(raw,list):raise ValueError('Unexpected v2 trade response')
        stamps=[]
        for item in raw:
            ts=flow_timestamp(item.get('timestamp'))
            if ts is None:raise ValueError('Undated trade feed')
            if str(item.get('condition_id',item.get('conditionId',condition))).lower()!=condition.lower():raise ValueError('Wrong trade market')
            stamps.append(ts)
            identity=item.get('sequence_id')
            if identity is None:identity=item.get('id')
            if identity is not None:
                key=str(identity)
                if key in seen:continue
                seen.add(key)
            items.append(item)
        nxt=next_cursor(payload)
        if not nxt or (stamps and min(stamps)<start):return items
        if nxt==cursor:raise ValueError('Repeated trade cursor')
        cursor=nxt
    raise ValueError('Incomplete required trade history: scan limit reached')

def breakout_metrics(items,token,end,window=_BREAKOUT_WINDOW,baseline_period=_BREAKOUT_BASELINE,cvd_candles=3):
    """end is an exclusive, aligned candle boundary. Volume is measured in shares."""
    bucket_count=max(baseline_period+1,cvd_candles)
    start=end-bucket_count*window
    candles=[{'volume':0.,'delta':0.,'trades':0,'max_size':0.,'close':None,'last_time':-1} for _ in range(bucket_count)]
    for item in items:
        if str(item.get('token_id') or item.get('asset'))!=token:continue
        ts=flow_timestamp(item.get('timestamp'))
        if ts is None:raise ValueError('Missing trade timestamp')
        if not start<=ts<end:continue
        price=finite_price(item.get('price'),1);size=finite_price(item.get('size'))
        side=str(item.get('side') or '').upper()
        if price is None or size is None or size<=0 or side not in ('BUY','SELL'):raise ValueError('Incomplete trade price, size or side')
        c=candles[int((ts-start)//window)]
        c['volume']+=size;c['delta']+=size if side=='BUY' else -size
        c['trades']+=1;c['max_size']=max(c['max_size'],size)
        # API pages arrive newest first; keep the first execution at equal timestamps.
        if ts>c['last_time']:c['last_time']=ts;c['close']=price
    last=candles[-1];baseline=sum(c['volume'] for c in candles[-baseline_period-1:-1])/baseline_period
    prior=next((c['close'] for c in reversed(candles[-baseline_period-1:-1]) if c['close'] is not None),None)
    return {'rvol':last['volume']/baseline if baseline>0 else None,
            'price_change':last['close']-prior if last['close'] is not None and prior is not None else None,
            'cvd_deltas':[c['delta'] for c in candles[-cvd_candles:]],
            'cvd':last['delta'],'cvd_ratio':last['delta']/last['volume'] if last['volume'] else None,
            'trade_volume':last['volume'],'trades':last['trades'],
            'max_trade_share':last['max_size']/last['volume'] if last['volume'] else None,
            'baseline_volume':baseline,'trade_end':end}

def breakout_candidate_group(group,window,books,threshold,baseline_period=_BREAKOUT_BASELINE,cvd_candles=3):
    now=int(time.time());end=now-now%window;condition=group[0]['condition']
    items=breakout_trade_history(condition,end-max(baseline_period+1,cvd_candles)*window)
    rows=[];missing=0
    for m in group:
        try:
            stats=breakout_metrics(items,m['id'],end,window,baseline_period,cvd_candles)
            depth=books[m['id']];observed=time.time()
            if observed-depth['book_time']>120:raise ValueError('Stale book')
            if stats['rvol'] is None or stats['price_change'] is None:continue
            rows.append({**m,**stats,**depth,'time':int(observed),'trade_source':'Data API v2 taker trades'})
        except (ValueError,TypeError,KeyError):missing+=1
    return rows,missing

def flow_scan_page(window,levels,threshold,cursor,anchor=0,breakout=False,expiry_hours=72,volume_min=_FLOW_VOLUME_MIN,baseline_period=_BREAKOUT_BASELINE,cvd_candles=3):
    anchor=anchor or int(time.time())
    key=(window,levels,threshold,cursor,anchor,breakout,expiry_hours,volume_min,baseline_period,cvd_candles)
    with _flow_page_lock:
        cached=_flow_page_cache.get(key)
        if cached and time.monotonic()-cached[0]<20:return cached[1]
        outcomes,nxt,contracts,invalid=flow_market_page(cursor,anchor,expiry_hours,volume_min)
        books,skipped=flow_batch_books(outcomes,levels)
        grouped={};filtered=0
        for m in outcomes:
            b=books.get(m['id'])
            if not b:continue
            if (b['obi']+1e-9<threshold) if breakout else (abs(b['obi'])<threshold or b['obi']==0):filtered+=1;continue
            grouped.setdefault(m['condition'],[]).append(m)
        rows=[]
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs={pool.submit(breakout_candidate_group,g,window,books,threshold,baseline_period,cvd_candles) if breakout else pool.submit(flow_candidate_group,g,window,books,threshold):len(g) for g in grouped.values()}
            for job in as_completed(jobs):
                try:
                    valid,missing=job.result();rows.extend(valid);skipped+=missing
                except Exception as exc:
                    skipped+=jobs[job];log.info('ORDER FLOW candidate skipped: %s',safe_upstream_error(exc))
        result={'rows':rows,'checked':len(outcomes),'contracts':contracts,'invalid_contracts':invalid,'skipped':skipped,'obi_filtered':filtered,'candidates':sum(map(len,grouped.values())),'next_cursor':nxt,'updated':int(time.time()),'expiry_hours':expiry_hours,'volume_min':volume_min}
        _flow_page_cache[key]=(time.monotonic(),result)
        while len(_flow_page_cache)>12:del _flow_page_cache[next(iter(_flow_page_cache))]
        log.info('ORDER FLOW PAGE: contracts=%d checked=%d obi_candidates=%d valid=%d skipped=%d more=%s',contracts,len(outcomes),result['candidates'],len(rows),skipped,bool(nxt))
        return result

@app.get('/api/strategies/order-flow-page')
def strategy_order_flow_page(window:int=Query(default=900,ge=60,le=1800),levels:int=Query(default=5,ge=1,le=20),obi:float=Query(default=.3,ge=0,le=1),cursor:str=Query(default='',max_length=4096),anchor:int=Query(default=0,ge=0)):
    if anchor and not time.time()-86400<=anchor<=time.time()+300:raise HTTPException(400,'Invalid scan start time')
    try:return flow_scan_page(window,levels,obi,cursor,anchor)
    except Exception as exc:
        log.warning('ORDER FLOW page failed: %s',safe_upstream_error(exc))
        raise HTTPException(502,'Market scan page unavailable; results may be incomplete')

@app.get('/api/strategies/volume-breakout-page')
def strategy_volume_breakout_page(levels:int=Query(default=5,ge=1,le=20),obi:float=Query(default=.2,ge=-1,le=1),cursor:str=Query(default='',max_length=4096),anchor:int=Query(default=0,ge=0),window:int=Query(default=900,ge=60,le=1800),expiry_hours:int=Query(default=72,ge=1,le=720),volume_min:float=Query(default=10000,ge=0,le=1e12),baseline_period:int=Query(default=20,ge=1,le=100),cvd_candles:int=Query(default=3,ge=1,le=100)):
    if anchor and not time.time()-86400<=anchor<=time.time()+300:raise HTTPException(400,'Invalid scan start time')
    if window not in (60,300,900,1800):raise HTTPException(400,'Unsupported breakout timeframe')
    try:return flow_scan_page(window,levels,obi,cursor,anchor,breakout=True,expiry_hours=expiry_hours,volume_min=volume_min,baseline_period=baseline_period,cvd_candles=cvd_candles)
    except Exception as exc:
        log.warning('VOLUME BREAKOUT page failed: %s',safe_upstream_error(exc))
        raise HTTPException(502,'Volume Breakout scan page unavailable; results may be incomplete')

_flow_snapshot_cache=OrderedDict()
_flow_snapshot_lock=threading.Lock()

def flow_indicator_snapshot(token,condition,window,levels):
    key=(token,condition,window,levels)
    with _flow_snapshot_lock:
        cached=_flow_snapshot_cache.get(key)
        started=time.monotonic()
        if cached and started-cached[0]<4:return cached[1]
        end=int(time.time())
        row={'id':token,'condition':condition,'time':end,'trade_end':end,'window':window,'levels':levels,'cvd_ratio':None,'obi':None}
        try:
            items,source=flow_trade_window(condition,window,end)
            row.update(flow_trade_summary(items,token,end-window,end))
            row['trade_source']=source
            if row['cvd_ratio'] is None:row['cvd_error']='No signed trades in this window'
        except Exception as exc:
            row['cvd_error']='Signed trade history unavailable or incomplete'
            log.info('ORDER FLOW indicator trades: %s',safe_upstream_error(exc))
        try:
            book=get('https://clob.polymarket.com/book',{'token_id':token})
            row.update(flow_book_summary(book,token,condition,levels,time.time()))
        except Exception as exc:
            row['obi_error']='Current two-sided order book unavailable'
            log.info('ORDER FLOW indicator book: %s',safe_upstream_error(exc))
        row['time']=int(time.time())
        _flow_snapshot_cache[key]=(started,row)
        _flow_snapshot_cache.move_to_end(key)
        while len(_flow_snapshot_cache)>32:_flow_snapshot_cache.popitem(last=False)
        return row

@app.get('/api/strategies/order-flow-indicators')
def strategy_flow_indicators(token:str=Query(min_length=1,max_length=100),condition:str=Query(min_length=66,max_length=66),window:int=Query(default=900,ge=60,le=1800),levels:int=Query(default=5,ge=1,le=20)):
    if not token.isdigit() or not re.fullmatch(r'0x[0-9a-fA-F]{64}',condition):raise HTTPException(400,'Invalid outcome or condition')
    return flow_indicator_snapshot(token,condition,window,levels)


# Bounded refresh batch; the browser can monitor an unlimited number of results in successive batches.
class FlowWatchTarget(BaseModel):
    id:str=Field(min_length=1,max_length=100)
    condition:str=Field(min_length=66,max_length=66)

class FlowWatchRequest(BaseModel):
    targets:list[FlowWatchTarget]=Field(min_length=1,max_length=30)
    window:int=Field(default=900,ge=60,le=1800)
    levels:int=Field(default=5,ge=1,le=20)

_flow_watch_lock=threading.Lock()
_flow_watch_cache=OrderedDict()

def flow_watch_group(group,window,books):
    end=int(time.time())
    condition=group[0]['condition']
    items=None;source=None
    try:items,source=flow_trade_window(condition,window,end)
    except Exception as exc:log.info('ORDER FLOW watch trades: %s',safe_upstream_error(exc))
    rows=[]
    for m in group:
        row={**m,'time':int(time.time()),'trade_end':end,'cvd_ratio':None,'obi':None}
        if items is not None:
            try:
                row.update(flow_trade_summary(items,m['id'],end-window,end))
                row['trade_source']=source
                if row['cvd_ratio'] is None:row['cvd_error']='No signed trades in this window'
            except (ValueError,TypeError,KeyError):row['cvd_error']='Incomplete signed trades'
        else:row['cvd_error']='Signed trades unavailable'
        book=books.get(m['id'])
        if book and abs(book['book_time']-end)<=120 and time.time()-book['book_time']<=120:row.update(book)
        else:row['obi_error']='Fresh two-sided book unavailable'
        rows.append(row)
    return rows

def flow_watch_snapshots(targets,window,levels):
    targets=list({m['id']:m for m in targets}.values())
    key=(tuple(sorted((m['id'],m['condition']) for m in targets)),window,levels)
    with _flow_watch_lock:
        cached=_flow_watch_cache.get(key)
        started=time.monotonic()
        if cached and started-cached[0]<4:return cached[1]
        books,_=flow_batch_books(targets,levels)
        groups={}
        for m in targets:groups.setdefault(m['condition'],[]).append(m)
        rows=[]
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs={pool.submit(flow_watch_group,g,window,books):g for g in groups.values()}
            for job in as_completed(jobs):
                try:rows.extend(job.result())
                except Exception as exc:
                    log.info('ORDER FLOW watch group: %s',safe_upstream_error(exc))
                    rows.extend({**m,'time':int(time.time()),'cvd_ratio':None,'obi':None,'cvd_error':'Refresh unavailable','obi_error':'Refresh unavailable'} for m in jobs[job])
        result={'rows':rows,'updated':int(time.time())}
        _flow_watch_cache[key]=(started,result)
        while len(_flow_watch_cache)>12:_flow_watch_cache.popitem(last=False)
        log.info('ORDER FLOW LIVE: targets=%d rows=%d elapsed=%.2fs',len(targets),len(rows),time.monotonic()-started)
        return result

@app.post('/api/strategies/order-flow-watch')
def strategy_flow_watch(req:FlowWatchRequest):
    targets=[{'id':m.id,'condition':m.condition} for m in req.targets]
    if any(not m['id'].isdigit() or not re.fullmatch(r'0x[0-9a-fA-F]{64}',m['condition']) for m in targets):raise HTTPException(400,'Invalid outcome or condition')
    return flow_watch_snapshots(targets,req.window,req.levels)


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
        try:
            candidates=polymarket_ranked(int(time.time()//30))
            if candidates:
                m=candidates[0];flow_collect(300,5,m['id'],m['condition'])
        except Exception as exc:log.warning('ORDER FLOW smoke failed: %s',safe_upstream_error(exc))
    threading.Thread(target=check,daemon=True,name='public-feed-check').start()

app.mount('/',StaticFiles(directory=Path(__file__).parent/'static',html=True),name='static')
