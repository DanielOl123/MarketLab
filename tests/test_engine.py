import pytest
from engine import frame,evaluate,backtest,indicators
from fastapi.testclient import TestClient
from app import app


def data(prices):
    return [dict(time=1700000000+i*60,open=p,high=p,low=p,close=p,volume=1) for i,p in enumerate(prices)]

def test_next_open_and_costs():
    d=frame(data([10,20,30,40])); r=backtest(d,{},'close > 10','close > 25',1000,0,0)
    assert [t['price'] for t in r['trades']]==[30,40]
    assert r['metrics']['net_profit']==pytest.approx(1000/3)
    fee=backtest(d,{},'close > 10','close > 25',1000,10,5)
    assert fee['metrics']['net_profit']<r['metrics']['net_profit']

def test_causality_and_reject_code():
    d=frame(data([1,2,3,4,5])); prefix=d.iloc[:3]
    assert evaluate('ema(close, 2)',d).iloc[2]==evaluate('ema(close, 2)',prefix).iloc[2]
    for expr in ['lag(close,-1)','__import__("os")','close.iloc[-1]']:
        with pytest.raises(ValueError):evaluate(expr,d)

def test_no_fill_last_signal():
    d=frame(data([1,2,3]));r=backtest(d,{},'close > 2','close < 1',100,0,0)
    assert r['trades']==[]
    assert r['metrics']['net_profit']==0

def test_api():
    c=TestClient(app);r=c.get('/api/demo');assert r.status_code==200
    rows=r.json()['rows']; r=c.post('/api/run',json={'rows':rows,'specs':[{'name':'m','expr':'sma(close, 5)'}]});assert r.status_code==200; assert len(r.json()['equity'])==500
    assert c.post('/api/run',json={'rows':rows,'kind':'observations'}).status_code==400
    assert c.get('/').status_code==200

def test_bad_data():
    d=data([1,2]);d[1]['time']=d[0]['time'];
    with pytest.raises(ValueError):frame(d)

def test_cloud_access(monkeypatch):
    monkeypatch.setenv('MARKETLAB_REQUIRE_AUTH','1')
    monkeypatch.delenv('MARKETLAB_PASSWORD',raising=False)
    c=TestClient(app)
    assert c.get('/health').status_code==200
    assert c.get('/').status_code==503
    monkeypatch.setenv('MARKETLAB_PASSWORD','test-only-long-password')
    assert c.get('/api/demo').status_code==401
    assert c.get('/',auth=('marketlab','wrong')).status_code==401
    assert c.get('/',auth=('marketlab','test-only-long-password')).status_code==200
    assert c.post('/api/run',auth=('marketlab','test-only-long-password'),json={},headers={'sec-fetch-site':'cross-site'}).status_code==403

def test_configured_pin_and_lockout(monkeypatch):
    from app import _login_failures
    _login_failures.clear()
    monkeypatch.setenv('MARKETLAB_REQUIRE_AUTH','1')
    monkeypatch.setenv('MARKETLAB_USERNAME','example')
    monkeypatch.setenv('MARKETLAB_PASSWORD','0000')
    monkeypatch.setenv('MARKETLAB_ALLOW_PIN','1')
    c=TestClient(app)
    try:
        assert c.get('/').status_code==401
        assert c.get('/',auth=('example','0000')).status_code==200
        for _ in range(5):
            assert c.get('/',auth=('example','wrong')).status_code==401
        assert c.get('/',auth=('example','0000')).status_code==429
    finally:
        _login_failures.clear()

def test_timeframe_aggregation():
    from app import timeframe,aggregate
    rows=[dict(time=i*60,open=10+i,high=11+i,low=9+i,close=10.5+i,volume=2) for i in range(6)]
    assert timeframe('3')==('minute',3,1)
    result=aggregate(rows,'minute',3,1)
    assert len(result)==2 and result[0]['close']==12.5 and result[0]['volume']==6
    assert timeframe('3M')==('month',3,1440)

def test_public_mode(monkeypatch):
    monkeypatch.setenv('MARKETLAB_PUBLIC','1')
    monkeypatch.setenv('MARKETLAB_PASSWORD','test-only-long-password')
    c=TestClient(app)
    assert c.get('/').status_code==200
    assert c.get('/api/ibkr/search?q=AAPL').status_code==503
    assert c.get('/api/demo').status_code==503
    assert c.post('/api/run',json={'rows':data([1,2,3])}).status_code==400

def test_custom_timeframe():
    from app import timeframe,bucket
    assert timeframe('2M')==('month',2,1440)
    assert timeframe('365D')==('minute',525600,1440)
    assert timeframe('45')==('minute',45,15)
    assert timeframe('1W')==('week',1,10080)

def test_observations_can_include_zero():
    from engine import frame
    assert frame(data([0,1]),allow_zero=True).close.iloc[0]==0

def test_polymarket_v2_parse():
    from app import parse_poly_points
    p={'data':[{'timestamp':100,'price':0.0},{'timestamp':'101','price':'0.4'},{'timestamp':102,'price':2}]}
    assert parse_poly_points(p,200)=={100:0,101:0.4}
    p={'data':[{'token_id':'1','timestamp':100,'price':0.6},{'token_id':'2','timestamp':101,'price':0.8}]}
    assert parse_poly_points(p,200,'1')=={100:0.6}

def test_polymarket_trade_candles():
    from app import parse_poly_trades,trade_candles
    payload={'data':[{'token_id':'1','timestamp':122,'price':.5},{'token_id':'1','timestamp':121,'price':.8},{'token_id':'1','timestamp':121,'price':.2},{'token_id':'2','timestamp':121,'price':.99}]}
    trades=parse_poly_trades(payload,200,'1')
    bars=trade_candles(trades,'minute',1)
    assert len(bars)==1 and bars[0]['trade_count']==3
    assert (bars[0]['open'],bars[0]['high'],bars[0]['low'],bars[0]['close'])==(.2,.8,.2,.5)

def test_archive_page_cursor():
    from app import next_cursor,trade_page
    assert next_cursor({'pagination':{'next_cursor':'next'}})=='next'
    assert next_cursor({'pagination':{}}) is None
    data={'data':[{'sequence_id':2,'token_id':'1','timestamp':122,'price':.6},{'sequence_id':1,'token_id':'1','timestamp':121,'price':.4}]}
    assert [v[0] for v in trade_page(data,'1')]==['seq:1','seq:2']

def test_added_indicator_functions():
    d=frame(data(list(range(1,81))))
    assert evaluate('wma(close, 3)',d).iloc[2]==pytest.approx(14/6)
    assert evaluate('obv()',d).iloc[-1]==79
    assert evaluate('mfi(14)',d).iloc[-1]==100
    assert evaluate('adx(14)',d).iloc[-1]==pytest.approx(100)
    assert evaluate('vwap()',d).iloc[-1]==pytest.approx(40.5)
    assert evaluate('cci(20)',d).notna().sum()==61
    for expr in ['wma(close, 0)','adx(2001)']:
        with pytest.raises(ValueError):evaluate(expr,d)

def test_named_search_uses_active_and_switches_to_keyset(monkeypatch):
    import app as m
    calls=[]
    def get(url,params):
        calls.append((url,params))
        if url.endswith('public-search'):
            return {'events':[{'id':'1'}],'pagination':{'hasMore':True,'totalResults':7222}}
        if 'after_cursor' not in params:return {'events':[{'id':'2'}],'next_cursor':'opaque'}
        assert params['after_cursor']=='opaque'
        return {'events':[{'id':'3'}]}
    monkeypatch.setattr(m,'get',get)
    events,cursor=m.poly_named_event_page('Bitcoin above','')
    assert events==[{'id':'1'}] and cursor=='events:'
    assert calls[0][1]['events_status']=='active'
    events,cursor=m.poly_named_event_page('Bitcoin above',cursor)
    assert events==[{'id':'2'}] and cursor=='events:opaque'
    events,cursor=m.poly_named_event_page('Bitcoin above',cursor)
    assert events==[{'id':'3'}] and cursor is None
    assert calls[1][1]['closed']=='false'

@pytest.mark.parametrize('api_order,sort,order,ascending', [
    (False,'end','endDate','true'),
    (True,'volume','volume24hr','false'),
    (True,'liquidity','liquidity','false'),
])
def test_market_discovery_filters_only_locally(monkeypatch,api_order,sort,order,ascending):
    import json
    from datetime import datetime, timezone
    import app as m
    now=1700000000
    config=m.discovery_config(json.dumps({'api_order':api_order,'sort':sort,'direction':'asc' if sort=='end' else 'desc',
        'filters':{'end':2,'volume':10000,'liquidity':100,'spread':2,'category':'sports'}}),'polymarket')
    calls=[]
    def market(i,end,volume,liquidity):
        return {'id':str(i),'endDate':datetime.fromtimestamp(end,timezone.utc).isoformat(),
                'volume24hr':volume,'liquidityNum':liquidity,'spread':.01}
    pages=[
        [market(1,now-86400,50000,500)],
        [market(2,now+3600,20000,50),market(3,now+3*86400,1000,10)]
    ]
    def get(url,params):
        assert url.endswith('/markets/keyset')
        calls.append(params.copy())
        i=len(calls)-1
        return {'markets':pages[i],'next_cursor':'next' if i==0 else None}
    monkeypatch.setattr(m,'get',get)
    def unexpected(*args,**kwargs):
        pytest.fail('A market outside the local filters reached contract normalization')
    monkeypatch.setattr(m,'poly_discovery_contracts',unexpected)
    items,cursor,count=m.poly_discovery_page('',config,'',now)
    assert items==[] and cursor and count==1
    items,cursor,count=m.poly_discovery_page('',config,cursor,now)
    assert items==[] and cursor is None and count==2
    expected={'closed':'false','limit':100,'order':order,'ascending':ascending,'include_tag':'true'}
    assert calls==[expected,{**expected,'after_cursor':'next'}]
    assert m.poly_discovery_prefilter(market(4,now+3600,20000,200),config,now,now+3600)

def test_metadata_deduplicates_and_preserves_order(monkeypatch):
    import app as m
    calls=[]
    monkeypatch.setattr(m,'poly_category_lookup',lambda event_id,bucket:calls.append(event_id) or 'Crypto')
    rows=m.enrich_poly_categories([{'event_id':'1'},{'event_id':'2','category':'Sports'},{'event_id':'1'}])
    assert calls==['1']
    assert [r['category'] for r in rows]==['Crypto','Sports','Crypto']

def test_pagination_normal_no_fallback(monkeypatch):
    import app as m
    monkeypatch.setattr(m,'get',lambda url,params:{'events':[{'id':'1'}],'pagination':{'hasMore':True,'totalResults':60}})
    assert m.poly_named_event_page('Bitcoin','')[1]=='2'

def test_gamma_retry_and_adaptive_parallelism(monkeypatch):
    from unittest.mock import Mock
    import app as m
    monkeypatch.setenv('MARKETLAB_KAGGLE_FAST','1')
    monkeypatch.setattr(m,'_gamma_cooldown',0.0)
    monkeypatch.setattr(m,'_gamma_next_request',{})
    monkeypatch.setattr(m.time,'sleep',lambda delay:None)
    monkeypatch.setattr(m,'discovery_memory_delay',lambda:100)
    assert m.category_parallelism()==64
    requester=Mock()
    requester.get.side_effect=[Mock(status_code=429,headers={'Retry-After':'2'}),Mock(status_code=200)]
    assert m.gamma_request(requester,'https://gamma-api.polymarket.com/events/keyset',{},True).status_code==200
    assert requester.get.call_count==2
    assert m.category_parallelism()==4
    monkeypatch.setattr(m,'_gamma_cooldown',0.0)
    monkeypatch.setattr(m,'discovery_memory_delay',lambda:1000)
    assert m.category_parallelism()==16


def test_kaggle_pipeline_overlaps_and_preserves_order():
    from threading import Event
    from kaggle_search import scan
    entered=Event()
    next_page=Event()
    def fetch(q,filters,cursor,batch,categories):
        assert not categories
        if cursor:
            assert entered.wait(2)
            next_page.set()
        return {'items':[{'event_id':cursor or 'first'}],
                'next_cursor':None if cursor else 'second','scanned':100,'delay_ms':100}
    def enrich(items):
        if items[0]['event_id']=='first':
            entered.set()
            assert next_page.wait(2)
        return [{**i,'category':'Sports'} for i in items]
    result=scan('','',lambda:False,fetch,lambda rows,c:list(rows),{'api_order':True},enrich_fn=enrich)
    assert result=={'state':'done','scanned':200,'items':[
        {'event_id':'first','category':'Sports'},{'event_id':'second','category':'Sports'}]}

def test_kaggle_pipeline_rejects_failed_page():
    from kaggle_search import scan
    def fetch(q,filters,cursor,batch,categories):
        return {'items':[],'next_cursor':'next','delay_ms':100,'page_error':bool(cursor)}
    with pytest.raises(RuntimeError,match='Search page failed'):
        scan('','',lambda:False,fetch,lambda rows,c:list(rows),{},enrich_fn=lambda rows:rows)


def test_gamma_endpoint_budgets():
    from app import gamma_rate_bucket
    base='https://gamma-api.polymarket.com/'
    assert gamma_rate_bucket(base+'markets/keyset')==('markets',27)
    assert gamma_rate_bucket(base+'events/keyset')==('events',45)
    assert gamma_rate_bucket(base+'tags')==('tags',18)
    assert gamma_rate_bucket(base+'public-search')==('public-search',31.5)
