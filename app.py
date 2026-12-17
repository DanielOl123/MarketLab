import os, math, random, time
from pathlib import Path
from datetime import datetime, timezone
from functools import lru_cache
import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from engine import frame,indicators,clean,backtest

app=FastAPI(title='MarketLab',version='0.9.52')

import base64, binascii, secrets, threading
from collections import deque, OrderedDict
from fastapi import Request
from fastapi.responses import JSONResponse

# Fail closed on Render if the owner has not configured a strong password.
# Local development remains usable without credentials.
_attempts = deque()
_quote_attempts = deque()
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
            is_quote=request.url.path in ('/api/polymarket/quote','/api/kraken/quote','/api/ibkr/quote')
            queue=_quote_attempts if is_quote else _attempts
            limit=300 if is_quote else 120
            while queue and now - queue[0] >= 60:
                queue.popleft()
            if len(queue) >= limit:
                return JSONResponse({'detail': 'API request limit; retry in one minute'}, status_code=429, headers={'Retry-After': '60'})
            queue.append(now)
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


_gamma_connections=threading.local()
def get(url,params=None):
    # Reuse the Gamma HTTPS connection within each worker; never share sessions across threads.
    requester=requests
    if url.startswith('https://gamma-api.polymarket.com/'):
        if not hasattr(_gamma_connections,'session'):
            _gamma_connections.session=requests.Session()
        requester=_gamma_connections.session
    r=requester.get(url,params=params,timeout=(4,9),headers={'Accept':'application/json','User-Agent':'MarketLab/0.6'});r.raise_for_status()
    if url.endswith('/markets/keyset') and (params or {}).get('order') and r.headers.get('X-Order-Fallback'):
        raise ValueError('Polymarket rejected end-date ordering' if params['order']=='endDate' else 'Polymarket rejected requested API ordering')
    return r.json()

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

def poly_end_date(m):
    # The market's scheduled end, not a guarantee of settlement time.
    value=m.get('endDate') or m.get('endDateIso')
    if not isinstance(value,str):return None
    try:
        dt=datetime.fromisoformat(value.replace('Z','+00:00'))
        if len(value)==10:return value
        if dt.tzinfo is None:return None
        return dt.isoformat()
    except ValueError:return None

@lru_cache(maxsize=4)
def polymarket_ranked(slot):
    import json
    markets=get('https://gamma-api.polymarket.com/markets',{'active':'true','closed':'false','limit':30,'order':'volume24hr','ascending':'false'})
    ranked=[]
    for m in markets if isinstance(markets,list) else []:
        if not poly_tradeable(m):continue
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
                      'price':prices[i] if i<len(prices) else None,'price_type':'Gamma outcome price','market_url':poly_event_url(m),'end_date':poly_end_date(m),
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

@lru_cache(maxsize=128)
def kraken_live_ticker(pair,slot):
    r=requests.get('https://api.kraken.com/0/public/Ticker',params={'pair':pair},timeout=(2,3))
    r.raise_for_status()
    payload=r.json()
    if payload.get('error'):raise ValueError('Ticker unavailable')
    result=payload['result']
    if len(result)!=1:raise ValueError('Unexpected ticker')
    price=ticker_price(next(iter(result.values())))
    if price is None or price<=0:raise ValueError('Ticker price unavailable')
    return price,time.time()

@app.get('/api/kraken/quote')
def live_kraken_quote(pair:str=Query(min_length=1,max_length=30),fidelity:str=Query(default='60',max_length=8)):
    if not pair.replace('/','').replace('-','').isalnum():raise HTTPException(400,'Invalid symbol')
    try:unit,n,_=timeframe(fidelity)
    except ValueError as exc:raise HTTPException(400,str(exc))
    try:
        price,stamp=kraken_live_ticker(pair.upper(),int(time.time()))
        key=pair.upper().replace('/','').replace('-','')
        m=next((x for x in kraken_pairs(int(time.time()//300)) if key in (x['id'].upper(),x['ticker_key'].upper(),x['label'].upper().replace('/',''))),None)
        currency=m['quote_unit'] if m else None
        rate=1.0 if currency=='USDC' else None
        if currency and rate is None:
            try:rate=kraken_price_context(int(time.time()//5))[1].get(currency)
            except Exception:pass
        return {'quote':price,'quote_type':'last trade','quote_time':stamp,'quote_bucket':bucket(int(stamp),unit,n),'live':True,'price_unit':currency,'usdc_rate':rate,'price_usdc':price*rate if rate is not None else None,'ws_symbol':m['label'] if m else None}
    except Exception:raise HTTPException(502,'Kraken live quote unavailable')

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
            if not poly_tradeable(event):continue
            for m in event.get('markets',[]) or []:
                if not poly_tradeable(m):continue
                tokens=m.get('clobTokenIds') or []; outcomes=m.get('outcomes') or []
                if isinstance(tokens,str):tokens=json.loads(tokens)
                if isinstance(outcomes,str):outcomes=json.loads(outcomes)
                prices=outcome_prices(m)
                for i,(token,o) in enumerate(zip(tokens,outcomes)):
                    out.append({'token':str(token),'condition':m.get('conditionId',''),'label':f"{m.get('question','Market')} — {o}"+(' [Closed]' if m.get('closed') else ''),'closed':bool(m.get('closed')),'price':prices[i] if i<len(prices) else None,'price_type':'Gamma outcome price','market_url':poly_event_url(m,event),'end_date':poly_end_date(m)})
        return sorted(out,key=lambda item:item.get('closed',False))[:100]
    except Exception as e:raise HTTPException(502,str(e))

def poly_tradeable(m):
    return isinstance(m,dict) and not (m.get('closed') or m.get('archived') or m.get('active') is False or m.get('acceptingOrders') is False or m.get('enableOrderBook') is False)

def poly_event_title_matches(title,q):
    terms=q.casefold().split()
    return all(term in title.casefold() for term in terms)

def poly_event_group(event):
    import re
    slug=event.get('slug')
    if not isinstance(slug,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,299}',slug):return None
    suffix='-more-markets'
    base=slug[:-len(suffix)] if slug.endswith(suffix) else slug
    return base or None

def poly_group_label(event):
    import re
    title=str(event.get('title') or '').strip()
    if poly_event_group(event) and str(event.get('slug')).endswith('-more-markets'):
        return re.sub(r'\s*[-–—:]?\s*More Markets\s*$','',title,flags=re.I).strip() or title
    return title

def poly_event_summary(event):
    if not poly_tradeable(event):return None
    eid=str(event.get('id') or '')
    if not eid.isdigit() or len(eid)>30:return None
    title=poly_group_label(event)
    if not title:return None
    group=poly_event_group(event)
    return {'event_id':eid,'label':title,'closed':bool(event.get('closed')),'end_date':poly_end_date(event),'group_key':'slug:'+group if group else 'id:'+eid}

def poly_event_contracts(event):
    if not poly_tradeable(event):return []
    import json
    result=[]
    seen=set()
    for m in event.get('markets') or []:
        if not poly_tradeable(m):continue
        try:
            tokens=m.get('clobTokenIds') or [];outcomes=m.get('outcomes') or []
            if isinstance(tokens,str):tokens=json.loads(tokens)
            if isinstance(outcomes,str):outcomes=json.loads(outcomes)
            if not isinstance(tokens,list) or not isinstance(outcomes,list) or not tokens or len(tokens)!=len(outcomes):continue
            condition=str(m.get('conditionId') or '')
            market_id=str(m.get('id') or condition or tokens[0])
            if market_id in seen:continue
            question=str(m.get('question') or 'Market')
            prices=outcome_prices(m);positions=[]
            for i,(token,outcome) in enumerate(zip(tokens,outcomes)):
                token=str(token)
                if not token.isdigit() or len(token)>100:continue
                positions.append({'id':token,'condition':condition,'label':question+' — '+str(outcome)+(' [Closed]' if m.get('closed') else ''),'outcome':str(outcome),'price':prices[i] if i<len(prices) else None,'market_url':poly_event_url(m,event),'end_date':poly_end_date(m)})
            if positions:
                seen.add(market_id)
                result.append({'market_id':market_id,'question':question,'group':str(m.get('groupItemTitle') or ''),'closed':bool(m.get('closed')),'positions':positions})
        except (ValueError,TypeError,IndexError):continue
    return sorted(result,key=lambda m:m['closed'])

@app.get('/api/polymarket/events')
def search_poly_events(q:str=Query(default='',max_length=100)):
    try:
        if q.strip():
            data=get('https://gamma-api.polymarket.com/public-search',{'q':q.strip(),'limit_per_type':30})
            events=data.get('events') or []
        else:
            events=get('https://gamma-api.polymarket.com/events',{'active':'true','closed':'false','limit':30,'order':'volume24hr','ascending':'false'})
        result=[];seen=set()
        for event in events:
            if not isinstance(event,dict):continue
            summary=poly_event_summary(event)
            if summary and poly_event_title_matches(summary['label'],q) and summary['event_id'] not in seen and (not isinstance(event.get('markets'),list) or bool(poly_event_contracts(event))):
                seen.add(summary['event_id']);result.append(summary)
        return sorted(result,key=lambda e:e['closed'])
    except Exception:raise HTTPException(502,'Polymarket event search unavailable')

def poly_related_events(event):
    base=poly_event_group(event)
    slug=event.get('slug')
    if not base:return [event],False
    import re
    if slug==base and not (event.get('gameId') or event.get('gameStatus') or event_sport_duration(event) is not None or re.search(r'-\d{4}-\d{2}-\d{2}
    standalone=event_id.startswith('m-')
    identifier=event_id[2:] if standalone else event_id
    if not identifier.isdigit() or len(identifier)>30:raise HTTPException(400,'Invalid event')
    try:
        if standalone:
            market=get('https://gamma-api.polymarket.com/markets/'+identifier)
            if str(market.get('id'))!=identifier:raise ValueError('Market mismatch')
            event={'id':identifier,'title':str(market.get('question') or 'Market'),'markets':[market]}
            contracts=poly_discovery_contracts(event,discovery_config(filters,'polymarket')) if filters else poly_event_contracts(event)
            return {'event_id':event_id,'label':event['title'],'closed':not poly_tradeable(market),'contracts':contracts}
        event=get('https://gamma-api.polymarket.com/events/'+event_id)
        summary=poly_event_summary(event)
        if not summary:return {'event_id':event_id,'label':str(event.get('title') or 'Event'),'closed':True,'contracts':[]}
        if summary['event_id']!=event_id:raise ValueError('Event mismatch')
        if grouped:
            events,partial=poly_related_events(event)
            return {**summary,'contracts':poly_group_contracts(events,discovery_config(filters,'polymarket') if filters else None),'partial_related':partial}
        return {**summary,'contracts':poly_discovery_contracts(event,discovery_config(filters,'polymarket')) if filters else poly_event_contracts(event)}
    except HTTPException:raise
    except Exception:raise HTTPException(502,'Polymarket event positions unavailable')


# Discovery snapshots are separate from live chart quotes.
DISCOVERY_FIELDS={'polymarket':{'category','volume','liquidity','end','price','spread','change'},'kraken':{'category','volume','price','spread'},'ibkr':set()}
DISCOVERY_SORT={'polymarket':{'volume','liquidity','end','price','spread','change','newest','name'},'kraken':{'volume','price','spread','name'},'ibkr':{'name'}}
POLY_API_SORT={'end':'endDate','volume':'volume24hr','total':'volume','liquidity':'liquidity','start':'startDate','newest':'createdAt','slug':'slug'}
def discovery_number(value):
    if isinstance(value,bool) or value is None or value=='':return None
    try:
        v=float(value)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError,OverflowError):return None
def discovery_time(value):
    if not isinstance(value,str):return None
    try:
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
        if d.tzinfo is None:
            if len(value)!=10:return None
            d=d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except (ValueError,OverflowError):return None
def discovery_config(raw,source):
    import json
    try:
        if len(raw)>4000:raise ValueError()
        data=json.loads(raw or '{}')
        if not isinstance(data,dict):raise ValueError()
        filters=data.get('filters',{})
        if not isinstance(filters,dict) or not set(filters)<=DISCOVERY_FIELDS[source]:raise ValueError()
        result={}
        for key,value in filters.items():
            if key=='category':
                if not isinstance(value,str) or not value or len(value)>80:raise ValueError()
                if value.lower()!='all':result[key]=value.lower()
            elif key=='price':
                if not isinstance(value,list) or len(value)!=2:raise ValueError()
                low,high=map(discovery_number,value)
                if low is None or high is None or low<0 or high<low or (source=='polymarket' and high>100):raise ValueError()
                result[key]=[low,high]
            else:
                number=discovery_number(value)
                if number is None or number<0 or (key=='end' and number==0):raise ValueError()
                result[key]=number
        api_order=source=='polymarket' and data.get('api_order') is True
        available=set(POLY_API_SORT) if api_order else DISCOVERY_SORT[source]
        sorts=data.get('sorts')
        if sorts is None:
            sorts=[{'key':data.get('sort','name' if source=='ibkr' else 'volume'),'direction':data.get('direction','desc')}]
        if not isinstance(sorts,list) or not 1<=len(sorts)<=len(available):raise ValueError()
        rules=[];seen=set()
        for rule in sorts:
            if not isinstance(rule,dict):raise ValueError()
            key=rule.get('key');direction=rule.get('direction')
            if not isinstance(key,str) or key not in available or key in seen or direction not in ('asc','desc'):raise ValueError()
            seen.add(key);rules.append({'key':key,'direction':direction})
        if api_order and any(r['direction']!=rules[0]['direction'] for r in rules):raise ValueError()
        event_end_sort=source=='polymarket' and data.get('event_end_sort') is True
        if event_end_sort and (not api_order or len(rules)!=1 or rules[0]['key']!='end'):raise ValueError()
        return {'filters':result,'sort':rules[0]['key'],'direction':rules[0]['direction'],'sorts':rules,'api_order':api_order,'event_end_sort':event_end_sort}
    except (ValueError,TypeError,KeyError):raise HTTPException(400,'Invalid filter or sort settings')
def discovery_categories(event,market):
    values=set()
    for obj in (event,market):
        for key in ('category','subcategory'):
            v=obj.get(key)
            if isinstance(v,str):values.add(v.lower().strip())
        for key in ('tags','categories'):
            for tag in obj.get(key) or []:
                if isinstance(tag,dict):
                    for k in ('label','slug'):
                        if isinstance(tag.get(k),str):values.add(tag[k].lower().strip())
                elif isinstance(tag,str):values.add(tag.lower().strip())
    return values
CATEGORY_ALIASES={'sports':{'sports','sport'},'politics':{'politics','political'},'crypto':{'crypto','cryptocurrency','cryptocurrencies'},'economics':{'economics','economy','finance','business'},'technology':{'technology','tech'},'science':{'science'},'entertainment':{'entertainment','pop culture','pop-culture','culture'}}
def metric_matches(metrics,filters,now):
    for k,target in filters.items():
        v=metrics.get(k)
        if k=='category':
            if not (set(v or []) & CATEGORY_ALIASES.get(target,{target})):return False
        elif v is None:return False
        elif k=='price':
            if not target[0]<=v<=target[1]:return False
        elif k=='end':
            if not now<=v<=now+target*86400:return False
        elif k=='spread':
            if v>target:return False
        elif v<target:return False
    return True
def discovery_sort_values(metrics,name,config):
    return [name.lower() if r['key']=='name' else metrics.get(r['key']) for r in config['sorts']]
def discovery_sort(items,config):
    # Stable lexicographic sorting, independently directed, missing values always last.
    ordered=list(items)
    for i in range(len(config['sorts'])-1,-1,-1):
        def key(item):
            values=item.get('sort_values')
            return values[i] if isinstance(values,list) and i<len(values) else item.get('sort_value') if i==0 else None
        known=[x for x in ordered if key(x) is not None]
        unknown=[x for x in ordered if key(x) is None]
        ordered=sorted(known,key=key,reverse=config['sorts'][i]['direction']=='desc')+unknown
    return ordered
def poly_discovery_volume(m):
    return discovery_number(m.get('volume24hr',m.get('volume_24hr')))
def poly_discovery_spread(m):
    spread=discovery_number(m.get('spread'))
    if spread is None:
        bid,ask=discovery_number(m.get('bestBid')),discovery_number(m.get('bestAsk'))
        if bid is not None and ask is not None and 0<=bid<=ask<=1:spread=ask-bid
    if spread is not None and not 0<=spread<=1:spread=None
    return round(spread*100,10) if spread is not None else None
def poly_discovery_prefilter(m,config,now,end):
    # The exact same metrics and thresholds as the full matcher, not total lifetime volume.
    filters=config['filters']
    if 'volume' in filters:
        volume=poly_discovery_volume(m)
        if volume is None or volume<filters['volume']:return False
    if 'spread' in filters:
        spread=poly_discovery_spread(m)
        if spread is None or spread>filters['spread']:return False
    if 'liquidity' in filters:
        liquidity=discovery_number(m.get('liquidityNum',m.get('liquidity')))
        if liquidity is None or liquidity<filters['liquidity']:return False
    if 'end' in filters and not now<=end<=now+filters['end']*86400:return False
    return True

# End discovery uses event-level timing, never a contract's settlement buffer as a game clock.
# Sport durations are coarse wall-clock estimates, not official finish times or predictions.
EVENT_SPORT_DURATIONS=[
    (('tennis','atp','wta','challenger','itf'),120),
    (('soccer','football-soccer','epl','uefa','ucl','laliga','la-liga','bundesliga','serie-a','ligue-1','mls','fifa','uel'),125),
    (('american-football','nfl','ncaaf','cfb'),195),
    (('basketball','nba','wnba','ncaab','cbb','euroleague'),135),
    (('ice-hockey','hockey','nhl','ahl'),150),
    (('baseball','mlb','npb','kbo'),180),
    (('volleyball',),110),
    (('rugby','rugby-union','rugby-league'),120),
    (('table-tennis','ping-pong'),45),
    (('badminton',),65),
]
def event_start_timestamp(event):
    # startDate is often the market opening date; do not infer a game's start from it.
    start=discovery_time(event.get('startTime'))
    if start is not None:return start
    starts={discovery_time(m.get('gameStartTime')) for m in event.get('markets') or [] if isinstance(m,dict)}
    starts.discard(None)
    return next(iter(starts)) if len(starts)==1 else None
def event_sport_duration(event):
    import re
    # Prefer sport/series/category metadata; slug prefixes cover common sports event slugs.
    sport=event.get('sport')
    values=[event.get('category'),event.get('subcategory'),event.get('seriesSlug'),str(event.get('slug') or '').split('-')[0]]
    if isinstance(sport,dict):values.extend(v for v in sport.values() if isinstance(v,str))
    elif isinstance(sport,str):values.append(sport)
    for tag in event.get('tags') or []:
        if isinstance(tag,dict):values.extend([tag.get('slug'),tag.get('label')])
        elif isinstance(tag,str):values.append(tag)
    for series in event.get('series') or []:
        if isinstance(series,dict):values.extend([series.get('slug'),series.get('title')])
    normalized=['-'+re.sub(r'[^a-z0-9]+','-',str(v or '').lower()).strip('-')+'-' for v in values]
    # Table tennis is distinct from tennis.
    if any('-table-tennis-' in v or '-ping-pong-' in v for v in normalized):return 45
    for aliases,minutes in EVENT_SPORT_DURATIONS:
        if any('-'+alias+'-' in v for v in normalized for alias in aliases):return minutes
    return None
def event_end_timing(event,now):
    if not poly_tradeable(event):return None
    finished=discovery_time(event.get('finishedTimestamp'))
    game_status=str(event.get('gameStatus') or '').lower().strip()
    if event.get('ended') is True or (finished is not None and finished<=now) or game_status in ('finished','ended','final','completed','cancelled','canceled','abandoned','ft'):return None
    start=event_start_timestamp(event)
    if event.get('live') is True:
        status='Live'
    elif start is not None and start>now:
        status='Upcoming'
    else:return None
    minutes=event_sport_duration(event)
    if minutes is not None:
        # Without a verified live clock, use the known start and typical wall duration.
        # Overrunning live games retain a small rolling estimate, never a past finish.
        end=(start if start is not None else now)+minutes*60
        if status=='Live':end=max(end,now+15*60)
        estimated=True
    else:
        end=discovery_time(event.get('endDate'))
        if end is None or end<=now or (status=='Upcoming' and end<start):return None
        estimated=False
    return {'event_status':status,'expected_end':end,'estimated_end':estimated,
            'end_date':datetime.fromtimestamp(end,timezone.utc).isoformat()}

def poly_discovery_contracts(event,config,now=None,event_ranking=False):
    if now is None:now=time.time()
    timing=event_end_timing(event,now) if config.get('event_end_sort') else None
    if config.get('event_end_sort') and timing is None:return []
    contracts=poly_event_contracts(event)
    raw={str(m.get('id') or m.get('conditionId') or (m.get('clobTokenIds') or [''])[0]):m for m in event.get('markets') or [] if isinstance(m,dict)}
    # Match the normalized market by ID, condition or token when IDs are absent.
    def raw_for(contract):
        m=raw.get(contract['market_id'])
        if m is not None:return m
        for candidate in event.get('markets') or []:
            if not isinstance(candidate,dict):continue
            import json
            tokens=candidate.get('clobTokenIds') or []
            try:
                if isinstance(tokens,str):tokens=json.loads(tokens)
                if tokens and str(tokens[0])==contract['market_id']:return candidate
            except (TypeError,ValueError):pass
        return {}
    result=[]
    for contract in contracts:
        m=raw_for(contract)
        spread=poly_discovery_spread(m)
        change=discovery_number(m.get('oneDayPriceChange'))
        volume=poly_discovery_volume(m)
        liquidity=discovery_number(m.get('liquidityNum',m.get('liquidity')))
        common={'category':discovery_categories(event,m),'volume':volume,'liquidity':liquidity,'end':discovery_time(poly_end_date(m)),'spread':spread,'change':abs(change)*100 if change is not None else None,'newest':discovery_time(m.get('createdAt'))}
        if timing:common['end']=timing['expected_end']
        # Earliest-end ranking must not prioritize contracts whose scheduled end has passed.
        if config['sort']=='end' and config['direction']=='asc' and (common['end'] is None or common['end']<=now):continue
        snapshot={'volume24h':volume if volume is not None and volume>=0 else None,'spread_cents':common['spread'],'end_date':poly_end_date(m)}
        if timing:snapshot.update(timing)
        positions=[]
        for pos in contract['positions']:
            metrics={**common,'price':pos['price']*100 if pos['price'] is not None else None}
            if not metric_matches(metrics,config['filters'],now):continue
            values=discovery_sort_values(metrics,str(event.get('title') or pos['label']) if event_ranking else pos['label'],config)
            positions.append({**pos,'sort_value':values[0],'sort_values':values})
        if positions:
            if not config.get('api_order'):positions=discovery_sort(positions,config)
            result.append({**contract,'positions':positions,'sort_value':positions[0]['sort_value'],'sort_values':positions[0]['sort_values'],'discovery_metrics':snapshot})
    return result if config.get('api_order') else discovery_sort(result,config)

def discovery_market_mode(q,config):
    return not config.get('event_end_sort') and not q.strip() and (config.get('api_order',False) or 'end' in config['filters'] or (config['sort']=='end' and config['direction']=='asc'))
def market_discovery_cursor(cursor,now):
    import json
    if not cursor:return '',now,None
    state=json.loads(cursor)
    after=state['after'];since=discovery_number(state['since']);last=discovery_number(state['last'])
    if not isinstance(after,str) or not after or since is None or since>now+60 or (last is not None and last<since):raise ValueError('Invalid market cursor')
    return after,since,last
def merge_market_discovery(old,new,config):
    if old is None:return new
    # The representative is the best single matching contract under all requested priorities.
    representative=old if config.get('api_order') else discovery_sort([old,new],config)[0]
    ids=sorted(set(old['matched_position_ids'])|set(new['matched_position_ids']))
    return {**representative,'matched_position_ids':ids,'match_count':len(ids)}
def poly_market_discovery_page(config,cursor,now):
    import json
    after,since,last=market_discovery_cursor(cursor,now)
    iso=lambda ts:datetime.fromtimestamp(ts,timezone.utc).isoformat()
    params={'closed':'false','limit':100,'order':'endDate','ascending':'true','end_date_min':iso(since)}
    cutoff=since+config['filters']['end']*86400 if 'end' in config['filters'] else None
    if cutoff is not None:params['end_date_max']=iso(cutoff)
    if 'category' in config['filters']:params['include_tag']='true'
    if after:params['after_cursor']=after
    data=get('https://gamma-api.polymarket.com/markets/keyset',params)
    markets=data['markets'];next_after=data.get('next_cursor') or None
    if not isinstance(markets,list):raise ValueError('Invalid market response')
    if next_after and (not isinstance(next_after,str) or next_after==after):raise ValueError('Repeated market cursor')
    result={};past_cutoff=False
    for m in markets:
        if not isinstance(m,dict):raise ValueError('Invalid market')
        end=discovery_time(poly_end_date(m))
        if end is not None:
            if last is not None and end<last:raise ValueError('Polymarket returned non-ascending end dates')
            last=end
        # The cutoff is fixed at the first page, even if a scan spans several minutes.
        if cutoff is not None and end is not None and end>cutoff:
            past_cutoff=True
            continue
        if not poly_tradeable(m) or end is None or end<=now:continue
        if not poly_discovery_prefilter(m,config,since,end):continue
        parents=m.get('events') or []
        if not isinstance(parents,list):raise ValueError('Invalid market events')
        # Preserve event grouping; the same market may belong to more than one event.
        candidates=[(e,poly_event_summary(e)) for e in parents if isinstance(e,dict)]
        if not candidates:
            mid=str(m.get('id') or '')
            if not mid.isdigit() or len(mid)>30:raise ValueError('Market without valid event or ID')
            label=str(m.get('question') or 'Market')
            candidates=[({}, {'event_id':'m-'+mid,'label':label,'closed':False,'end_date':poly_end_date(m)})]
        for e,summary in candidates:
            if not summary:continue
            contracts=poly_discovery_contracts({**e,'title':summary['label'],'markets':[m]},config,since,event_ranking=True)
            if not contracts:continue
            representative=contracts[0]
            ids=sorted({v['id'] for c in contracts for v in c['positions']})
            item={**summary,'match_count':len(ids),'matched_position_ids':ids,'sort_value':representative['sort_value'],'sort_values':representative['sort_values'],'discovery_metrics':representative['discovery_metrics'],'matching_contract':representative['question']}
            eid=summary['event_id'];result[eid]=merge_market_discovery(result.get(eid),item,config)
    next_cursor=json.dumps({'after':next_after,'since':since,'last':last},separators=(',',':')) if next_after and not past_cutoff else None
    return list(result.values()),next_cursor,len(markets)


def poly_api_sort_vector(m,keys):
    values=[]
    for key in keys:
        if key=='end':v=discovery_time(poly_end_date(m))
        elif key in ('start','newest'):v=discovery_time(m.get(POLY_API_SORT[key]))
        elif key=='slug':v=m.get('slug') if isinstance(m.get('slug'),str) else None
        elif key=='volume':v=poly_discovery_volume(m)
        elif key=='total':v=discovery_number(m.get('volumeNum',m.get('volume')))
        else:v=discovery_number(m.get('liquidityNum',m.get('liquidity')))
        values.append(v)
    return values
def poly_api_order_compare(left,right):
    # Unknown field values make this comparison inconclusive; never reorder to compensate.
    for a,b in zip(left,right):
        if a is None or b is None:return 0
        if a<b:return -1
        if a>b:return 1
    return 0
def poly_api_discovery_page(q,config,cursor,now):
    import json
    keys=[r['key'] for r in config['sorts']]
    asc=config['direction']=='asc';order=','.join(POLY_API_SORT[k] for k in keys)
    since=now;after='';last=None
    if cursor:
        state=json.loads(cursor);since=discovery_number(state['since']);after=state['after'];last=state['last']
        if since is None or since>now+60 or not isinstance(after,str) or not after or state.get('order')!=order or state.get('asc')!=asc or not isinstance(last,(list,type(None))) or (last is not None and len(last)!=len(keys)):raise ValueError('Invalid API cursor')
    iso=lambda ts:datetime.fromtimestamp(ts,timezone.utc).isoformat()
    params={'closed':'false','limit':100,'order':order,'ascending':str(asc).lower(),'end_date_min':iso(since)}
    cutoff=since+config['filters']['end']*86400 if 'end' in config['filters'] else None
    if cutoff is not None:params['end_date_max']=iso(cutoff)
    if 'category' in config['filters']:params['include_tag']='true'
    if after:params['after_cursor']=after
    data=get('https://gamma-api.polymarket.com/markets/keyset',params)
    markets=data['markets'];next_after=data.get('next_cursor') or None
    if not isinstance(markets,list):raise ValueError('Invalid market response')
    if next_after and (not isinstance(next_after,str) or next_after==after):raise ValueError('Repeated market cursor')
    result={};past_cutoff=False
    terms=q.casefold().split()
    for m in markets:
        if not isinstance(m,dict):raise ValueError('Invalid market')
        vector=poly_api_sort_vector(m,keys)
        if last is not None and poly_api_order_compare(last,vector)*(1 if asc else -1)>0:raise ValueError('Polymarket returned inconsistent API ordering')
        last=vector
        end=discovery_time(poly_end_date(m))
        if cutoff is not None and end is not None and end>cutoff:
            if keys[0]=='end' and asc:past_cutoff=True
            continue
        if not poly_tradeable(m) or end is None or end<=now or not poly_discovery_prefilter(m,config,since,end):continue
        parents=m.get('events') or []
        if not isinstance(parents,list):raise ValueError('Invalid market events')
        candidates=[(e,poly_event_summary(e)) for e in parents if isinstance(e,dict)]
        if not candidates:
            mid=str(m.get('id') or '')
            if not mid.isdigit() or len(mid)>30:raise ValueError('Market without valid event or ID')
            label=str(m.get('question') or 'Market')
            candidates=[({}, {'event_id':'m-'+mid,'label':label,'closed':False,'end_date':poly_end_date(m)})]
        for e,summary in candidates:
            if not summary:continue
            hay=' '.join(str(v or '') for v in (summary['label'],m.get('question'),m.get('slug'),e.get('slug'),m.get('groupItemTitle'))).casefold()
            if terms and not all(term in hay for term in terms):continue
            contracts=poly_discovery_contracts({**e,'title':summary['label'],'markets':[m]},config,since,event_ranking=True)
            if not contracts:continue
            representative=contracts[0];ids=list(dict.fromkeys(v['id'] for c in contracts for v in c['positions']))
            item={**summary,'match_count':len(ids),'matched_position_ids':ids,'sort_value':vector[0],'sort_values':vector,'discovery_metrics':representative['discovery_metrics'],'matching_contract':representative['question']}
            eid=summary['event_id'];result[eid]=merge_market_discovery(result.get(eid),item,config)
    next_cursor=json.dumps({'after':next_after,'since':since,'last':last,'order':order,'asc':asc},separators=(',',':')) if next_after and not past_cutoff else None
    return list(result.values()),next_cursor,len(markets)

def poly_named_discovery_page(q,cursor):
    # Explicit name search is independent of general discovery filters and API market ordering.
    page=int(cursor or '1')
    if page<1:raise ValueError('Invalid page')
    data=get('https://gamma-api.polymarket.com/public-search',{'q':q.strip(),'limit_per_type':50,'page':page,'search_profiles':'false','search_tags':'false'})
    events=data.get('events') or []
    if not isinstance(events,list):raise ValueError('Invalid event search response')
    result=[];seen=set()
    for event in events:
        summary=poly_event_summary(event)
        if not summary or summary['event_id'] in seen or not poly_event_title_matches(summary['label'],q):continue
        contracts=poly_event_contracts(event)
        ids=list(dict.fromkeys(v['id'] for c in contracts for v in c['positions']))
        if not ids:continue
        seen.add(summary['event_id'])
        result.append({**summary,'match_count':len(ids),'matched_position_ids':ids})
    pagination=data.get('pagination') or {}
    next_cursor=str(page+1) if pagination.get('hasMore') and events else None
    return result,next_cursor,len(events)

def poly_event_end_page(config,cursor,now):
    import json
    # Two independent event streams. No endDate restriction on the upstream query:
    # a currently playing match may have a settlement deadline days in the future.
    since=now;phase='live';after=''
    if cursor:
        state=json.loads(cursor);since=discovery_number(state['since']);phase=state['phase'];after=state['after']
        if since is None or since>now+60 or since<now-86400 or phase not in ('live','upcoming') or not isinstance(after,str):raise ValueError('Invalid event cursor')
    params={'closed':'false','limit':100,'order':'id','ascending':'true'}
    iso=lambda ts:datetime.fromtimestamp(ts,timezone.utc).isoformat()
    if phase=='live':params['live']='true'
    else:
        params['start_time_min']=iso(since)
        if 'end' in config['filters']:params['start_time_max']=iso(since+config['filters']['end']*86400)
    if after:params['after_cursor']=after
    data=get('https://gamma-api.polymarket.com/events/keyset',params)
    events=data['events'];next_after=data.get('next_cursor') or None
    if not isinstance(events,list):raise ValueError('Invalid event response')
    if next_after and (not isinstance(next_after,str) or next_after==after):raise ValueError('Repeated market cursor')
    result={}
    for event in events:
        if not isinstance(event,dict):raise ValueError('Invalid event')
        summary=poly_event_summary(event)
        timing=event_end_timing(event,since)
        if not summary or not timing:continue
        if timing['event_status']!=('Live' if phase=='live' else 'Upcoming'):continue
        contracts=poly_discovery_contracts(event,config,since,event_ranking=True)
        if not contracts:continue
        representative=contracts[0]
        ids=list(dict.fromkeys(v['id'] for c in contracts for v in c['positions']))
        item={**summary,**timing,'match_count':len(ids),'matched_position_ids':ids,
              'sort_value':timing['expected_end'],'sort_values':[timing['expected_end']],
              'discovery_metrics':representative['discovery_metrics'],'matching_contract':representative['question']}
        result[summary['event_id']]=item
    state={'since':since,'phase':phase,'after':next_after} if next_after else {'since':since,'phase':'upcoming','after':''} if phase=='live' else None
    return discovery_sort(list(result.values()),config),json.dumps(state,separators=(',',':')) if state else None,len(events)

def poly_discovery_page(q,config,cursor,now):
    if config.get('event_end_sort') and not q.strip():return poly_event_end_page(config,cursor,now)
    if config.get('api_order'):
        if q.strip():return poly_named_discovery_page(q,cursor)
        return poly_api_discovery_page(q,config,cursor,now)
    if discovery_market_mode(q,config):return poly_market_discovery_page(config,cursor,now)
    if q.strip():
        page=int(cursor or '1')
        if page<1:raise ValueError('Invalid page')
        data=get('https://gamma-api.polymarket.com/public-search',{'q':q.strip(),'limit_per_type':50,'page':page,'search_profiles':'false','search_tags':'false'})
        events=data.get('events') or []
        pagination=data.get('pagination') or {}
        next_cursor=str(page+1) if pagination.get('hasMore') and events else None
    else:
        params={'closed':'false','limit':100,'order':'id','ascending':'true'}
        if cursor:params['after_cursor']=cursor
        data=get('https://gamma-api.polymarket.com/events/keyset',params)
        events=data['events'];next_cursor=data.get('next_cursor') or None
    result=[]
    for event in events:
        summary=poly_event_summary(event)
        if not summary or not poly_event_title_matches(summary['label'],q):continue
        contracts=poly_discovery_contracts(event,config,now,event_ranking=True)
        if not contracts:continue
        representative=contracts[0]
        result.append({**summary,'match_count':sum(len(c['positions']) for c in contracts),'sort_value':representative['sort_value'],'sort_values':representative['sort_values'],'discovery_metrics':representative['discovery_metrics'],'matching_contract':representative['question']})
    return result,next_cursor,len(events)

@app.get('/api/polymarket/discover')
def discover_poly(q:str='',filters:str='',cursor:str='',batch:int=1):
    config=discovery_config(filters,'polymarket')
    if len(q)>100 or len(cursor)>8000 or batch!=1:raise HTTPException(400,'Only one discovery page per request is supported')
    now=time.time();market_mode=discovery_market_mode(q,config)
    try:
        items,next_cursor,count=poly_discovery_page(q,config,cursor,now)
        if next_cursor and next_cursor==cursor:raise ValueError('Repeated search page')
    except HTTPException:raise
    except Exception as exc:
        detail='Polymarket discovery page unavailable'
        if isinstance(exc,ValueError) and str(exc) in ('Polymarket returned non-ascending end dates','Polymarket rejected end-date ordering','Polymarket rejected requested API ordering','Polymarket returned inconsistent API ordering','Repeated market cursor','Repeated search page'):detail=str(exc)
        raise HTTPException(502,detail)
    return {'items':items if config.get('api_order') else discovery_sort(items,config),'next_cursor':next_cursor,'scanned':count,'pages':1,'page_error':None,'scan_unit':'contracts' if market_mode else 'events'}

@app.get('/api/kraken/discover')
def discover_kraken(q:str='',filters:str=''):
    config=discovery_config(filters,'kraken')
    if len(q)>100:raise HTTPException(400,'Invalid search')
    try:
        pairs=kraken_pairs(int(time.time()//300));ticks,rates=kraken_price_context(int(time.time()//5))
        normalize=lambda v:''.join(c for c in v.upper().replace('XBT','BTC') if c.isalnum())
        term=normalize(q);result=[]
        for pair in pairs:
            if term and term not in normalize(pair['label']) and term not in normalize(pair['id']):continue
            item=kraken_result(pair,ticks,rates)
            tick=ticks.get(pair['ticker_key']) or ticks.get(pair['id']) or {}
            bid=discovery_number((tick.get('b') or [None])[0]);ask=discovery_number((tick.get('a') or [None])[0])
            spread=(ask-bid)/((ask+bid)/2)*100 if bid is not None and ask is not None and 0<bid<=ask else None
            category=pair['quote_unit'].lower()
            metrics={'category':{category,'other' if category not in ('usdc','usd','eur') else category},'volume':item['volume24h'],'price':item['price'],'spread':spread}
            if not metric_matches(metrics,config['filters'],time.time()):continue
            values=discovery_sort_values(metrics,str(item.get('label') or pair.get('label') or item.get('id') or pair.get('id') or ''),config)
            result.append({**item,'sort_value':values[0],'sort_values':values})
        return discovery_sort(result,config)
    except HTTPException:raise
    except Exception:raise HTTPException(502,'Kraken discovery unavailable')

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
    try:
        m=poly_market(token,int(time.time()//300))
        return {'market_url':poly_event_url(m),'end_date':poly_end_date(m)}
    except Exception as exc:
        log.info('Polymarket event link: %s',safe_upstream_error(exc))
        return {'market_url':None,'end_date':None}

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

@lru_cache(maxsize=256)
def poly_live_midpoint(token,slot):
    r=requests.get('https://clob.polymarket.com/midpoint',params={'token_id':token},timeout=(2,3),headers={'Accept':'application/json','User-Agent':'MarketLab/0.9'})
    r.raise_for_status()
    price=float(r.json()['mid'])
    if not math.isfinite(price) or not 0<=price<=1:raise ValueError('Invalid midpoint')
    return price,time.time()

@app.get('/api/polymarket/quote')
def live_poly_quote(token:str=Query(min_length=1,max_length=100),fidelity:str=Query(default='60',max_length=8)):
    if not token.isdigit():raise HTTPException(400,'Invalid outcome token')
    try:unit,n,_=timeframe(fidelity)
    except ValueError as exc:raise HTTPException(400,str(exc))
    try:price,stamp=poly_live_midpoint(token,int(time.time()))
    except Exception:raise HTTPException(502,'Live midpoint unavailable')
    return {'quote':price,'quote_type':'midpoint','quote_time':stamp,'quote_bucket':bucket(int(stamp),unit,n),'live':True}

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

@app.get('/api/ibkr/quote')
def live_ibkr_quote(conid:int=Query(gt=0),fidelity:str=Query(default='60',max_length=8)):
    base=os.getenv('IBKR_GATEWAY_URL')
    if not base:raise HTTPException(503,'Interactive Brokers is not connected yet. Configure its authenticated gateway first.')
    try:unit,n,_=timeframe(fidelity)
    except ValueError as exc:raise HTTPException(400,str(exc))
    try:
        r=requests.get(base.rstrip('/')+'/iserver/marketdata/snapshot',params={'conids':str(conid),'fields':'31,6509'},timeout=(2,4),verify=os.getenv('IBKR_CA_BUNDLE') or True)
        r.raise_for_status()
        item=next((v for v in r.json() if isinstance(v,dict) and str(v.get('conid'))==str(conid)),{})
        price=finite_price(item.get('31'))
        if price is None or price<=0:raise ValueError('Quote not ready')
        mode=str(item.get('6509') or '')[:1]
        stamp=time.time()
        return {'quote':price,'quote_type':'last trade','quote_time':stamp,'quote_bucket':bucket(int(stamp),unit,n),'live':mode=='R','availability':mode}
    except Exception:raise HTTPException(502,'IBKR snapshot unavailable; check session and market data subscription')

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
,base)):
        return [event],False
    other_slug=base if slug!=base else base+'-more-markets'
    try:
        other=get('https://gamma-api.polymarket.com/events/slug/'+other_slug)
        if not isinstance(other,dict) or other.get('slug')!=other_slug or poly_event_group(other)!=base or not str(other.get('id') or '').isdigit():
            return [event],True
        a,b=event.get('gameId'),other.get('gameId')
        if a and b and str(a)!=str(b):return [event],True
        return ([other,event] if other_slug==base else [event,other]),False
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code==404:return [event],False
        return [event],True
    except Exception:return [event],True

def poly_group_contracts(events,config=None,now=None):
    if now is None:now=time.time()
    contracts=[];seen=set()
    for event in events:
        rows=poly_discovery_contracts(event,config,now) if config else poly_event_contracts(event)
        for contract in rows:
            positions=[p for p in contract['positions'] if p['id'] not in seen]
            if not positions:continue
            seen.update(p['id'] for p in positions)
            contracts.append({**contract,'positions':positions})
    return contracts

@app.get('/api/polymarket/event/{event_id}')
def get_poly_event(event_id:str,filters:str='',grouped:bool=False):
    standalone=event_id.startswith('m-')
    identifier=event_id[2:] if standalone else event_id
    if not identifier.isdigit() or len(identifier)>30:raise HTTPException(400,'Invalid event')
    try:
        if standalone:
            market=get('https://gamma-api.polymarket.com/markets/'+identifier)
            if str(market.get('id'))!=identifier:raise ValueError('Market mismatch')
            event={'id':identifier,'title':str(market.get('question') or 'Market'),'markets':[market]}
            contracts=poly_discovery_contracts(event,discovery_config(filters,'polymarket')) if filters else poly_event_contracts(event)
            return {'event_id':event_id,'label':event['title'],'closed':not poly_tradeable(market),'contracts':contracts}
        event=get('https://gamma-api.polymarket.com/events/'+event_id)
        summary=poly_event_summary(event)
        if not summary:return {'event_id':event_id,'label':str(event.get('title') or 'Event'),'closed':True,'contracts':[]}
        if summary['event_id']!=event_id:raise ValueError('Event mismatch')
        return {**summary,'contracts':poly_discovery_contracts(event,discovery_config(filters,'polymarket')) if filters else poly_event_contracts(event)}
    except HTTPException:raise
    except Exception:raise HTTPException(502,'Polymarket event positions unavailable')


# Discovery snapshots are separate from live chart quotes.
DISCOVERY_FIELDS={'polymarket':{'category','volume','liquidity','end','price','spread','change'},'kraken':{'category','volume','price','spread'},'ibkr':set()}
DISCOVERY_SORT={'polymarket':{'volume','liquidity','end','price','spread','change','newest','name'},'kraken':{'volume','price','spread','name'},'ibkr':{'name'}}
POLY_API_SORT={'end':'endDate','volume':'volume24hr','total':'volume','liquidity':'liquidity','start':'startDate','newest':'createdAt','slug':'slug'}
def discovery_number(value):
    if isinstance(value,bool) or value is None or value=='':return None
    try:
        v=float(value)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError,OverflowError):return None
def discovery_time(value):
    if not isinstance(value,str):return None
    try:
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
        if d.tzinfo is None:
            if len(value)!=10:return None
            d=d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except (ValueError,OverflowError):return None
def discovery_config(raw,source):
    import json
    try:
        if len(raw)>4000:raise ValueError()
        data=json.loads(raw or '{}')
        if not isinstance(data,dict):raise ValueError()
        filters=data.get('filters',{})
        if not isinstance(filters,dict) or not set(filters)<=DISCOVERY_FIELDS[source]:raise ValueError()
        result={}
        for key,value in filters.items():
            if key=='category':
                if not isinstance(value,str) or not value or len(value)>80:raise ValueError()
                if value.lower()!='all':result[key]=value.lower()
            elif key=='price':
                if not isinstance(value,list) or len(value)!=2:raise ValueError()
                low,high=map(discovery_number,value)
                if low is None or high is None or low<0 or high<low or (source=='polymarket' and high>100):raise ValueError()
                result[key]=[low,high]
            else:
                number=discovery_number(value)
                if number is None or number<0 or (key=='end' and number==0):raise ValueError()
                result[key]=number
        api_order=source=='polymarket' and data.get('api_order') is True
        available=set(POLY_API_SORT) if api_order else DISCOVERY_SORT[source]
        sorts=data.get('sorts')
        if sorts is None:
            sorts=[{'key':data.get('sort','name' if source=='ibkr' else 'volume'),'direction':data.get('direction','desc')}]
        if not isinstance(sorts,list) or not 1<=len(sorts)<=len(available):raise ValueError()
        rules=[];seen=set()
        for rule in sorts:
            if not isinstance(rule,dict):raise ValueError()
            key=rule.get('key');direction=rule.get('direction')
            if not isinstance(key,str) or key not in available or key in seen or direction not in ('asc','desc'):raise ValueError()
            seen.add(key);rules.append({'key':key,'direction':direction})
        if api_order and any(r['direction']!=rules[0]['direction'] for r in rules):raise ValueError()
        event_end_sort=source=='polymarket' and data.get('event_end_sort') is True
        if event_end_sort and (not api_order or len(rules)!=1 or rules[0]['key']!='end'):raise ValueError()
        return {'filters':result,'sort':rules[0]['key'],'direction':rules[0]['direction'],'sorts':rules,'api_order':api_order,'event_end_sort':event_end_sort}
    except (ValueError,TypeError,KeyError):raise HTTPException(400,'Invalid filter or sort settings')
def discovery_categories(event,market):
    values=set()
    for obj in (event,market):
        for key in ('category','subcategory'):
            v=obj.get(key)
            if isinstance(v,str):values.add(v.lower().strip())
        for key in ('tags','categories'):
            for tag in obj.get(key) or []:
                if isinstance(tag,dict):
                    for k in ('label','slug'):
                        if isinstance(tag.get(k),str):values.add(tag[k].lower().strip())
                elif isinstance(tag,str):values.add(tag.lower().strip())
    return values
CATEGORY_ALIASES={'sports':{'sports','sport'},'politics':{'politics','political'},'crypto':{'crypto','cryptocurrency','cryptocurrencies'},'economics':{'economics','economy','finance','business'},'technology':{'technology','tech'},'science':{'science'},'entertainment':{'entertainment','pop culture','pop-culture','culture'}}
def metric_matches(metrics,filters,now):
    for k,target in filters.items():
        v=metrics.get(k)
        if k=='category':
            if not (set(v or []) & CATEGORY_ALIASES.get(target,{target})):return False
        elif v is None:return False
        elif k=='price':
            if not target[0]<=v<=target[1]:return False
        elif k=='end':
            if not now<=v<=now+target*86400:return False
        elif k=='spread':
            if v>target:return False
        elif v<target:return False
    return True
def discovery_sort_values(metrics,name,config):
    return [name.lower() if r['key']=='name' else metrics.get(r['key']) for r in config['sorts']]
def discovery_sort(items,config):
    # Stable lexicographic sorting, independently directed, missing values always last.
    ordered=list(items)
    for i in range(len(config['sorts'])-1,-1,-1):
        def key(item):
            values=item.get('sort_values')
            return values[i] if isinstance(values,list) and i<len(values) else item.get('sort_value') if i==0 else None
        known=[x for x in ordered if key(x) is not None]
        unknown=[x for x in ordered if key(x) is None]
        ordered=sorted(known,key=key,reverse=config['sorts'][i]['direction']=='desc')+unknown
    return ordered
def poly_discovery_volume(m):
    return discovery_number(m.get('volume24hr',m.get('volume_24hr')))
def poly_discovery_spread(m):
    spread=discovery_number(m.get('spread'))
    if spread is None:
        bid,ask=discovery_number(m.get('bestBid')),discovery_number(m.get('bestAsk'))
        if bid is not None and ask is not None and 0<=bid<=ask<=1:spread=ask-bid
    if spread is not None and not 0<=spread<=1:spread=None
    return round(spread*100,10) if spread is not None else None
def poly_discovery_prefilter(m,config,now,end):
    # The exact same metrics and thresholds as the full matcher, not total lifetime volume.
    filters=config['filters']
    if 'volume' in filters:
        volume=poly_discovery_volume(m)
        if volume is None or volume<filters['volume']:return False
    if 'spread' in filters:
        spread=poly_discovery_spread(m)
        if spread is None or spread>filters['spread']:return False
    if 'liquidity' in filters:
        liquidity=discovery_number(m.get('liquidityNum',m.get('liquidity')))
        if liquidity is None or liquidity<filters['liquidity']:return False
    if 'end' in filters and not now<=end<=now+filters['end']*86400:return False
    return True

# End discovery uses event-level timing, never a contract's settlement buffer as a game clock.
# Sport durations are coarse wall-clock estimates, not official finish times or predictions.
EVENT_SPORT_DURATIONS=[
    (('tennis','atp','wta','challenger','itf'),120),
    (('soccer','football-soccer','epl','uefa','ucl','laliga','la-liga','bundesliga','serie-a','ligue-1','mls','fifa','uel'),125),
    (('american-football','nfl','ncaaf','cfb'),195),
    (('basketball','nba','wnba','ncaab','cbb','euroleague'),135),
    (('ice-hockey','hockey','nhl','ahl'),150),
    (('baseball','mlb','npb','kbo'),180),
    (('volleyball',),110),
    (('rugby','rugby-union','rugby-league'),120),
    (('table-tennis','ping-pong'),45),
    (('badminton',),65),
]
def event_start_timestamp(event):
    # startDate is often the market opening date; do not infer a game's start from it.
    start=discovery_time(event.get('startTime'))
    if start is not None:return start
    starts={discovery_time(m.get('gameStartTime')) for m in event.get('markets') or [] if isinstance(m,dict)}
    starts.discard(None)
    return next(iter(starts)) if len(starts)==1 else None
def event_sport_duration(event):
    import re
    # Prefer sport/series/category metadata; slug prefixes cover common sports event slugs.
    sport=event.get('sport')
    values=[event.get('category'),event.get('subcategory'),event.get('seriesSlug'),str(event.get('slug') or '').split('-')[0]]
    if isinstance(sport,dict):values.extend(v for v in sport.values() if isinstance(v,str))
    elif isinstance(sport,str):values.append(sport)
    for tag in event.get('tags') or []:
        if isinstance(tag,dict):values.extend([tag.get('slug'),tag.get('label')])
        elif isinstance(tag,str):values.append(tag)
    for series in event.get('series') or []:
        if isinstance(series,dict):values.extend([series.get('slug'),series.get('title')])
    normalized=['-'+re.sub(r'[^a-z0-9]+','-',str(v or '').lower()).strip('-')+'-' for v in values]
    # Table tennis is distinct from tennis.
    if any('-table-tennis-' in v or '-ping-pong-' in v for v in normalized):return 45
    for aliases,minutes in EVENT_SPORT_DURATIONS:
        if any('-'+alias+'-' in v for v in normalized for alias in aliases):return minutes
    return None
def event_end_timing(event,now):
    if not poly_tradeable(event):return None
    finished=discovery_time(event.get('finishedTimestamp'))
    game_status=str(event.get('gameStatus') or '').lower().strip()
    if event.get('ended') is True or (finished is not None and finished<=now) or game_status in ('finished','ended','final','completed','cancelled','canceled','abandoned','ft'):return None
    start=event_start_timestamp(event)
    if event.get('live') is True:
        status='Live'
    elif start is not None and start>now:
        status='Upcoming'
    else:return None
    minutes=event_sport_duration(event)
    if minutes is not None:
        # Without a verified live clock, use the known start and typical wall duration.
        # Overrunning live games retain a small rolling estimate, never a past finish.
        end=(start if start is not None else now)+minutes*60
        if status=='Live':end=max(end,now+15*60)
        estimated=True
    else:
        end=discovery_time(event.get('endDate'))
        if end is None or end<=now or (status=='Upcoming' and end<start):return None
        estimated=False
    return {'event_status':status,'expected_end':end,'estimated_end':estimated,
            'end_date':datetime.fromtimestamp(end,timezone.utc).isoformat()}

def poly_discovery_contracts(event,config,now=None,event_ranking=False):
    if now is None:now=time.time()
    timing=event_end_timing(event,now) if config.get('event_end_sort') else None
    if config.get('event_end_sort') and timing is None:return []
    contracts=poly_event_contracts(event)
    raw={str(m.get('id') or m.get('conditionId') or (m.get('clobTokenIds') or [''])[0]):m for m in event.get('markets') or [] if isinstance(m,dict)}
    # Match the normalized market by ID, condition or token when IDs are absent.
    def raw_for(contract):
        m=raw.get(contract['market_id'])
        if m is not None:return m
        for candidate in event.get('markets') or []:
            if not isinstance(candidate,dict):continue
            import json
            tokens=candidate.get('clobTokenIds') or []
            try:
                if isinstance(tokens,str):tokens=json.loads(tokens)
                if tokens and str(tokens[0])==contract['market_id']:return candidate
            except (TypeError,ValueError):pass
        return {}
    result=[]
    for contract in contracts:
        m=raw_for(contract)
        spread=poly_discovery_spread(m)
        change=discovery_number(m.get('oneDayPriceChange'))
        volume=poly_discovery_volume(m)
        liquidity=discovery_number(m.get('liquidityNum',m.get('liquidity')))
        common={'category':discovery_categories(event,m),'volume':volume,'liquidity':liquidity,'end':discovery_time(poly_end_date(m)),'spread':spread,'change':abs(change)*100 if change is not None else None,'newest':discovery_time(m.get('createdAt'))}
        if timing:common['end']=timing['expected_end']
        # Earliest-end ranking must not prioritize contracts whose scheduled end has passed.
        if config['sort']=='end' and config['direction']=='asc' and (common['end'] is None or common['end']<=now):continue
        snapshot={'volume24h':volume if volume is not None and volume>=0 else None,'spread_cents':common['spread'],'end_date':poly_end_date(m)}
        if timing:snapshot.update(timing)
        positions=[]
        for pos in contract['positions']:
            metrics={**common,'price':pos['price']*100 if pos['price'] is not None else None}
            if not metric_matches(metrics,config['filters'],now):continue
            values=discovery_sort_values(metrics,str(event.get('title') or pos['label']) if event_ranking else pos['label'],config)
            positions.append({**pos,'sort_value':values[0],'sort_values':values})
        if positions:
            if not config.get('api_order'):positions=discovery_sort(positions,config)
            result.append({**contract,'positions':positions,'sort_value':positions[0]['sort_value'],'sort_values':positions[0]['sort_values'],'discovery_metrics':snapshot})
    return result if config.get('api_order') else discovery_sort(result,config)

def discovery_market_mode(q,config):
    return not config.get('event_end_sort') and not q.strip() and (config.get('api_order',False) or 'end' in config['filters'] or (config['sort']=='end' and config['direction']=='asc'))
def market_discovery_cursor(cursor,now):
    import json
    if not cursor:return '',now,None
    state=json.loads(cursor)
    after=state['after'];since=discovery_number(state['since']);last=discovery_number(state['last'])
    if not isinstance(after,str) or not after or since is None or since>now+60 or (last is not None and last<since):raise ValueError('Invalid market cursor')
    return after,since,last
def merge_market_discovery(old,new,config):
    if old is None:return new
    # The representative is the best single matching contract under all requested priorities.
    representative=old if config.get('api_order') else discovery_sort([old,new],config)[0]
    ids=sorted(set(old['matched_position_ids'])|set(new['matched_position_ids']))
    return {**representative,'matched_position_ids':ids,'match_count':len(ids)}
def poly_market_discovery_page(config,cursor,now):
    import json
    after,since,last=market_discovery_cursor(cursor,now)
    iso=lambda ts:datetime.fromtimestamp(ts,timezone.utc).isoformat()
    params={'closed':'false','limit':100,'order':'endDate','ascending':'true','end_date_min':iso(since)}
    cutoff=since+config['filters']['end']*86400 if 'end' in config['filters'] else None
    if cutoff is not None:params['end_date_max']=iso(cutoff)
    if 'category' in config['filters']:params['include_tag']='true'
    if after:params['after_cursor']=after
    data=get('https://gamma-api.polymarket.com/markets/keyset',params)
    markets=data['markets'];next_after=data.get('next_cursor') or None
    if not isinstance(markets,list):raise ValueError('Invalid market response')
    if next_after and (not isinstance(next_after,str) or next_after==after):raise ValueError('Repeated market cursor')
    result={};past_cutoff=False
    for m in markets:
        if not isinstance(m,dict):raise ValueError('Invalid market')
        end=discovery_time(poly_end_date(m))
        if end is not None:
            if last is not None and end<last:raise ValueError('Polymarket returned non-ascending end dates')
            last=end
        # The cutoff is fixed at the first page, even if a scan spans several minutes.
        if cutoff is not None and end is not None and end>cutoff:
            past_cutoff=True
            continue
        if not poly_tradeable(m) or end is None or end<=now:continue
        if not poly_discovery_prefilter(m,config,since,end):continue
        parents=m.get('events') or []
        if not isinstance(parents,list):raise ValueError('Invalid market events')
        # Preserve event grouping; the same market may belong to more than one event.
        candidates=[(e,poly_event_summary(e)) for e in parents if isinstance(e,dict)]
        if not candidates:
            mid=str(m.get('id') or '')
            if not mid.isdigit() or len(mid)>30:raise ValueError('Market without valid event or ID')
            label=str(m.get('question') or 'Market')
            candidates=[({}, {'event_id':'m-'+mid,'label':label,'closed':False,'end_date':poly_end_date(m)})]
        for e,summary in candidates:
            if not summary:continue
            contracts=poly_discovery_contracts({**e,'title':summary['label'],'markets':[m]},config,since,event_ranking=True)
            if not contracts:continue
            representative=contracts[0]
            ids=sorted({v['id'] for c in contracts for v in c['positions']})
            item={**summary,'match_count':len(ids),'matched_position_ids':ids,'sort_value':representative['sort_value'],'sort_values':representative['sort_values'],'discovery_metrics':representative['discovery_metrics'],'matching_contract':representative['question']}
            eid=summary['event_id'];result[eid]=merge_market_discovery(result.get(eid),item,config)
    next_cursor=json.dumps({'after':next_after,'since':since,'last':last},separators=(',',':')) if next_after and not past_cutoff else None
    return list(result.values()),next_cursor,len(markets)


def poly_api_sort_vector(m,keys):
    values=[]
    for key in keys:
        if key=='end':v=discovery_time(poly_end_date(m))
        elif key in ('start','newest'):v=discovery_time(m.get(POLY_API_SORT[key]))
        elif key=='slug':v=m.get('slug') if isinstance(m.get('slug'),str) else None
        elif key=='volume':v=poly_discovery_volume(m)
        elif key=='total':v=discovery_number(m.get('volumeNum',m.get('volume')))
        else:v=discovery_number(m.get('liquidityNum',m.get('liquidity')))
        values.append(v)
    return values
def poly_api_order_compare(left,right):
    # Unknown field values make this comparison inconclusive; never reorder to compensate.
    for a,b in zip(left,right):
        if a is None or b is None:return 0
        if a<b:return -1
        if a>b:return 1
    return 0
def poly_api_discovery_page(q,config,cursor,now):
    import json
    keys=[r['key'] for r in config['sorts']]
    asc=config['direction']=='asc';order=','.join(POLY_API_SORT[k] for k in keys)
    since=now;after='';last=None
    if cursor:
        state=json.loads(cursor);since=discovery_number(state['since']);after=state['after'];last=state['last']
        if since is None or since>now+60 or not isinstance(after,str) or not after or state.get('order')!=order or state.get('asc')!=asc or not isinstance(last,(list,type(None))) or (last is not None and len(last)!=len(keys)):raise ValueError('Invalid API cursor')
    iso=lambda ts:datetime.fromtimestamp(ts,timezone.utc).isoformat()
    params={'closed':'false','limit':100,'order':order,'ascending':str(asc).lower(),'end_date_min':iso(since)}
    cutoff=since+config['filters']['end']*86400 if 'end' in config['filters'] else None
    if cutoff is not None:params['end_date_max']=iso(cutoff)
    if 'category' in config['filters']:params['include_tag']='true'
    if after:params['after_cursor']=after
    data=get('https://gamma-api.polymarket.com/markets/keyset',params)
    markets=data['markets'];next_after=data.get('next_cursor') or None
    if not isinstance(markets,list):raise ValueError('Invalid market response')
    if next_after and (not isinstance(next_after,str) or next_after==after):raise ValueError('Repeated market cursor')
    result={};past_cutoff=False
    terms=q.casefold().split()
    for m in markets:
        if not isinstance(m,dict):raise ValueError('Invalid market')
        vector=poly_api_sort_vector(m,keys)
        if last is not None and poly_api_order_compare(last,vector)*(1 if asc else -1)>0:raise ValueError('Polymarket returned inconsistent API ordering')
        last=vector
        end=discovery_time(poly_end_date(m))
        if cutoff is not None and end is not None and end>cutoff:
            if keys[0]=='end' and asc:past_cutoff=True
            continue
        if not poly_tradeable(m) or end is None or end<=now or not poly_discovery_prefilter(m,config,since,end):continue
        parents=m.get('events') or []
        if not isinstance(parents,list):raise ValueError('Invalid market events')
        candidates=[(e,poly_event_summary(e)) for e in parents if isinstance(e,dict)]
        if not candidates:
            mid=str(m.get('id') or '')
            if not mid.isdigit() or len(mid)>30:raise ValueError('Market without valid event or ID')
            label=str(m.get('question') or 'Market')
            candidates=[({}, {'event_id':'m-'+mid,'label':label,'closed':False,'end_date':poly_end_date(m)})]
        for e,summary in candidates:
            if not summary:continue
            hay=' '.join(str(v or '') for v in (summary['label'],m.get('question'),m.get('slug'),e.get('slug'),m.get('groupItemTitle'))).casefold()
            if terms and not all(term in hay for term in terms):continue
            contracts=poly_discovery_contracts({**e,'title':summary['label'],'markets':[m]},config,since,event_ranking=True)
            if not contracts:continue
            representative=contracts[0];ids=list(dict.fromkeys(v['id'] for c in contracts for v in c['positions']))
            item={**summary,'match_count':len(ids),'matched_position_ids':ids,'sort_value':vector[0],'sort_values':vector,'discovery_metrics':representative['discovery_metrics'],'matching_contract':representative['question']}
            eid=summary['event_id'];result[eid]=merge_market_discovery(result.get(eid),item,config)
    next_cursor=json.dumps({'after':next_after,'since':since,'last':last,'order':order,'asc':asc},separators=(',',':')) if next_after and not past_cutoff else None
    return list(result.values()),next_cursor,len(markets)

def poly_named_discovery_page(q,cursor):
    # Explicit name search is independent of general discovery filters and API market ordering.
    page=int(cursor or '1')
    if page<1:raise ValueError('Invalid page')
    data=get('https://gamma-api.polymarket.com/public-search',{'q':q.strip(),'limit_per_type':50,'page':page,'search_profiles':'false','search_tags':'false'})
    events=data.get('events') or []
    if not isinstance(events,list):raise ValueError('Invalid event search response')
    result=[];seen=set()
    for event in events:
        summary=poly_event_summary(event)
        if not summary or summary['event_id'] in seen or not poly_event_title_matches(summary['label'],q):continue
        contracts=poly_event_contracts(event)
        ids=list(dict.fromkeys(v['id'] for c in contracts for v in c['positions']))
        if not ids:continue
        seen.add(summary['event_id'])
        result.append({**summary,'match_count':len(ids),'matched_position_ids':ids})
    pagination=data.get('pagination') or {}
    next_cursor=str(page+1) if pagination.get('hasMore') and events else None
    return result,next_cursor,len(events)

def poly_event_end_page(config,cursor,now):
    import json
    # Two independent event streams. No endDate restriction on the upstream query:
    # a currently playing match may have a settlement deadline days in the future.
    since=now;phase='live';after=''
    if cursor:
        state=json.loads(cursor);since=discovery_number(state['since']);phase=state['phase'];after=state['after']
        if since is None or since>now+60 or since<now-86400 or phase not in ('live','upcoming') or not isinstance(after,str):raise ValueError('Invalid event cursor')
    params={'closed':'false','limit':100,'order':'id','ascending':'true'}
    iso=lambda ts:datetime.fromtimestamp(ts,timezone.utc).isoformat()
    if phase=='live':params['live']='true'
    else:
        params['start_time_min']=iso(since)
        if 'end' in config['filters']:params['start_time_max']=iso(since+config['filters']['end']*86400)
    if after:params['after_cursor']=after
    data=get('https://gamma-api.polymarket.com/events/keyset',params)
    events=data['events'];next_after=data.get('next_cursor') or None
    if not isinstance(events,list):raise ValueError('Invalid event response')
    if next_after and (not isinstance(next_after,str) or next_after==after):raise ValueError('Repeated market cursor')
    result={}
    for event in events:
        if not isinstance(event,dict):raise ValueError('Invalid event')
        summary=poly_event_summary(event)
        timing=event_end_timing(event,since)
        if not summary or not timing:continue
        if timing['event_status']!=('Live' if phase=='live' else 'Upcoming'):continue
        contracts=poly_discovery_contracts(event,config,since,event_ranking=True)
        if not contracts:continue
        representative=contracts[0]
        ids=list(dict.fromkeys(v['id'] for c in contracts for v in c['positions']))
        item={**summary,**timing,'match_count':len(ids),'matched_position_ids':ids,
              'sort_value':timing['expected_end'],'sort_values':[timing['expected_end']],
              'discovery_metrics':representative['discovery_metrics'],'matching_contract':representative['question']}
        result[summary['event_id']]=item
    state={'since':since,'phase':phase,'after':next_after} if next_after else {'since':since,'phase':'upcoming','after':''} if phase=='live' else None
    return discovery_sort(list(result.values()),config),json.dumps(state,separators=(',',':')) if state else None,len(events)

def poly_discovery_page(q,config,cursor,now):
    if config.get('event_end_sort') and not q.strip():return poly_event_end_page(config,cursor,now)
    if config.get('api_order'):
        if q.strip():return poly_named_discovery_page(q,cursor)
        return poly_api_discovery_page(q,config,cursor,now)
    if discovery_market_mode(q,config):return poly_market_discovery_page(config,cursor,now)
    if q.strip():
        page=int(cursor or '1')
        if page<1:raise ValueError('Invalid page')
        data=get('https://gamma-api.polymarket.com/public-search',{'q':q.strip(),'limit_per_type':50,'page':page,'search_profiles':'false','search_tags':'false'})
        events=data.get('events') or []
        pagination=data.get('pagination') or {}
        next_cursor=str(page+1) if pagination.get('hasMore') and events else None
    else:
        params={'closed':'false','limit':100,'order':'id','ascending':'true'}
        if cursor:params['after_cursor']=cursor
        data=get('https://gamma-api.polymarket.com/events/keyset',params)
        events=data['events'];next_cursor=data.get('next_cursor') or None
    result=[]
    for event in events:
        summary=poly_event_summary(event)
        if not summary or not poly_event_title_matches(summary['label'],q):continue
        contracts=poly_discovery_contracts(event,config,now,event_ranking=True)
        if not contracts:continue
        representative=contracts[0]
        result.append({**summary,'match_count':sum(len(c['positions']) for c in contracts),'sort_value':representative['sort_value'],'sort_values':representative['sort_values'],'discovery_metrics':representative['discovery_metrics'],'matching_contract':representative['question']})
    return result,next_cursor,len(events)

@app.get('/api/polymarket/discover')
def discover_poly(q:str='',filters:str='',cursor:str='',batch:int=1):
    config=discovery_config(filters,'polymarket')
    if len(q)>100 or len(cursor)>8000 or batch!=1:raise HTTPException(400,'Only one discovery page per request is supported')
    now=time.time();market_mode=discovery_market_mode(q,config)
    try:
        items,next_cursor,count=poly_discovery_page(q,config,cursor,now)
        if next_cursor and next_cursor==cursor:raise ValueError('Repeated search page')
    except HTTPException:raise
    except Exception as exc:
        detail='Polymarket discovery page unavailable'
        if isinstance(exc,ValueError) and str(exc) in ('Polymarket returned non-ascending end dates','Polymarket rejected end-date ordering','Polymarket rejected requested API ordering','Polymarket returned inconsistent API ordering','Repeated market cursor','Repeated search page'):detail=str(exc)
        raise HTTPException(502,detail)
    return {'items':items if config.get('api_order') else discovery_sort(items,config),'next_cursor':next_cursor,'scanned':count,'pages':1,'page_error':None,'scan_unit':'contracts' if market_mode else 'events'}

@app.get('/api/kraken/discover')
def discover_kraken(q:str='',filters:str=''):
    config=discovery_config(filters,'kraken')
    if len(q)>100:raise HTTPException(400,'Invalid search')
    try:
        pairs=kraken_pairs(int(time.time()//300));ticks,rates=kraken_price_context(int(time.time()//5))
        normalize=lambda v:''.join(c for c in v.upper().replace('XBT','BTC') if c.isalnum())
        term=normalize(q);result=[]
        for pair in pairs:
            if term and term not in normalize(pair['label']) and term not in normalize(pair['id']):continue
            item=kraken_result(pair,ticks,rates)
            tick=ticks.get(pair['ticker_key']) or ticks.get(pair['id']) or {}
            bid=discovery_number((tick.get('b') or [None])[0]);ask=discovery_number((tick.get('a') or [None])[0])
            spread=(ask-bid)/((ask+bid)/2)*100 if bid is not None and ask is not None and 0<bid<=ask else None
            category=pair['quote_unit'].lower()
            metrics={'category':{category,'other' if category not in ('usdc','usd','eur') else category},'volume':item['volume24h'],'price':item['price'],'spread':spread}
            if not metric_matches(metrics,config['filters'],time.time()):continue
            values=discovery_sort_values(metrics,str(item.get('label') or pair.get('label') or item.get('id') or pair.get('id') or ''),config)
            result.append({**item,'sort_value':values[0],'sort_values':values})
        return discovery_sort(result,config)
    except HTTPException:raise
    except Exception:raise HTTPException(502,'Kraken discovery unavailable')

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
    try:
        m=poly_market(token,int(time.time()//300))
        return {'market_url':poly_event_url(m),'end_date':poly_end_date(m)}
    except Exception as exc:
        log.info('Polymarket event link: %s',safe_upstream_error(exc))
        return {'market_url':None,'end_date':None}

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

@lru_cache(maxsize=256)
def poly_live_midpoint(token,slot):
    r=requests.get('https://clob.polymarket.com/midpoint',params={'token_id':token},timeout=(2,3),headers={'Accept':'application/json','User-Agent':'MarketLab/0.9'})
    r.raise_for_status()
    price=float(r.json()['mid'])
    if not math.isfinite(price) or not 0<=price<=1:raise ValueError('Invalid midpoint')
    return price,time.time()

@app.get('/api/polymarket/quote')
def live_poly_quote(token:str=Query(min_length=1,max_length=100),fidelity:str=Query(default='60',max_length=8)):
    if not token.isdigit():raise HTTPException(400,'Invalid outcome token')
    try:unit,n,_=timeframe(fidelity)
    except ValueError as exc:raise HTTPException(400,str(exc))
    try:price,stamp=poly_live_midpoint(token,int(time.time()))
    except Exception:raise HTTPException(502,'Live midpoint unavailable')
    return {'quote':price,'quote_type':'midpoint','quote_time':stamp,'quote_bucket':bucket(int(stamp),unit,n),'live':True}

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

@app.get('/api/ibkr/quote')
def live_ibkr_quote(conid:int=Query(gt=0),fidelity:str=Query(default='60',max_length=8)):
    base=os.getenv('IBKR_GATEWAY_URL')
    if not base:raise HTTPException(503,'Interactive Brokers is not connected yet. Configure its authenticated gateway first.')
    try:unit,n,_=timeframe(fidelity)
    except ValueError as exc:raise HTTPException(400,str(exc))
    try:
        r=requests.get(base.rstrip('/')+'/iserver/marketdata/snapshot',params={'conids':str(conid),'fields':'31,6509'},timeout=(2,4),verify=os.getenv('IBKR_CA_BUNDLE') or True)
        r.raise_for_status()
        item=next((v for v in r.json() if isinstance(v,dict) and str(v.get('conid'))==str(conid)),{})
        price=finite_price(item.get('31'))
        if price is None or price<=0:raise ValueError('Quote not ready')
        mode=str(item.get('6509') or '')[:1]
        stamp=time.time()
        return {'quote':price,'quote_type':'last trade','quote_time':stamp,'quote_bucket':bucket(int(stamp),unit,n),'live':mode=='R','availability':mode}
    except Exception:raise HTTPException(502,'IBKR snapshot unavailable; check session and market data subscription')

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
