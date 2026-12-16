"""Deterministic build-time smoke test for every built-in formula preset."""
import json, math
from engine import frame, indicators, evaluate
checks=json.loads("[[\"ema20\",[{\"name\":\"ema20\",\"expr\":\"ema(close, 20)\"}]],[\"ema50\",[{\"name\":\"ema50\",\"expr\":\"ema(close, 50)\"}]],[\"sma200\",[{\"name\":\"sma200\",\"expr\":\"sma(close, 200)\"}]],[\"bollinger\",[{\"name\":\"bbmid\",\"expr\":\"sma(close, 20)\"},{\"name\":\"bbupper\",\"expr\":\"sma(close, 20) + 2 * std(close, 20)\"},{\"name\":\"bblower\",\"expr\":\"sma(close, 20) - 2 * std(close, 20)\"}]],[\"rsi14\",[{\"name\":\"rsi14\",\"expr\":\"rsi(close, 14)\"}]],[\"macd\",[{\"name\":\"macd\",\"expr\":\"ema(close, 12) - ema(close, 26)\"},{\"name\":\"signal\",\"expr\":\"ema(macd, 9)\"}]],[\"sma20\",[{\"name\":\"sma20\",\"expr\":\"sma(close, 20)\"}]],[\"sma50\",[{\"name\":\"sma50\",\"expr\":\"sma(close, 50)\"}]],[\"ema9\",[{\"name\":\"ema9\",\"expr\":\"ema(close, 9)\"}]],[\"ema200\",[{\"name\":\"ema200\",\"expr\":\"ema(close, 200)\"}]],[\"wma20\",[{\"name\":\"wma20\",\"expr\":\"wma(close, 20)\"}]],[\"atr14\",[{\"name\":\"atr14\",\"expr\":\"atr(14)\"}]],[\"stoch\",[{\"name\":\"stochk\",\"expr\":\"100 * (close - lowest(low, 14)) / (highest(high, 14) - lowest(low, 14))\"},{\"name\":\"stochd\",\"expr\":\"sma(stochk, 3)\"}]],[\"stochrsi\",[{\"name\":\"srsi\",\"expr\":\"100 * (rsi(close, 14) - lowest(rsi(close, 14), 14)) / (highest(rsi(close, 14), 14) - lowest(rsi(close, 14), 14))\"}]],[\"cci20\",[{\"name\":\"cci20\",\"expr\":\"cci(20)\"}]],[\"roc12\",[{\"name\":\"roc12\",\"expr\":\"roc(close, 12)\"}]],[\"momentum\",[{\"name\":\"mom10\",\"expr\":\"close - lag(close, 10)\"}]],[\"williams\",[{\"name\":\"willr\",\"expr\":\"-100 * (highest(high, 14) - close) / (highest(high, 14) - lowest(low, 14))\"}]],[\"donchian\",[{\"name\":\"donhi\",\"expr\":\"highest(high, 20)\"},{\"name\":\"donlo\",\"expr\":\"lowest(low, 20)\"},{\"name\":\"donmid\",\"expr\":\"(donhi + donlo) / 2\"}]],[\"keltner\",[{\"name\":\"kcmid\",\"expr\":\"ema(close, 20)\"},{\"name\":\"kchi\",\"expr\":\"kcmid + 2 * atr(10)\"},{\"name\":\"kclo\",\"expr\":\"kcmid - 2 * atr(10)\"}]],[\"adx14\",[{\"name\":\"adx14\",\"expr\":\"adx(14)\"}]],[\"obv\",[{\"name\":\"obv_line\",\"expr\":\"obv()\"}]],[\"mfi14\",[{\"name\":\"mfi14\",\"expr\":\"mfi(14)\"}]],[\"vwma20\",[{\"name\":\"vwma20\",\"expr\":\"sma(close * volume, 20) / sma(volume, 20)\"}]],[\"vwap\",[{\"name\":\"vwap_day\",\"expr\":\"vwap()\"}]],[\"awesome\",[{\"name\":\"ao\",\"expr\":\"sma((high + low) / 2, 5) - sma((high + low) / 2, 34)\"}]],[\"std20\",[{\"name\":\"std20\",\"expr\":\"std(close, 20)\"}]]]")
rows=[]
for i in range(420):
    p=100+i*0.15+math.sin(i/5)*4
    rows.append(dict(time=1700000000+i*60,open=p-.2,high=p+1,low=p-1,close=p,volume=100+i%31))
d=frame(rows)
for name,specs in checks:
    result=indicators(d,specs)
    for k,v in result.items():
        assert len(v)==len(d) and v.notna().any(), (name,k)
assert abs(evaluate('wma(close, 3)',d).iloc[2]-(rows[0]['close']+2*rows[1]['close']+3*rows[2]['close'])/6)<1e-8
print(f'INDICATOR SMOKE CHECK: {len(checks)} formula presets passed')

from engine import indicator_available
sma=[{'name':'m','expr':'sma(close, 20)'}]
assert indicator_available(d,sma,'ohlcv') is not None
assert indicator_available(d.iloc[:10],sma,'ohlcv') is None
assert indicator_available(d,[{'name':'a','expr':'atr(14)'}],'observations') is None
assert indicator_available(d,[{'name':'v','expr':'obv()'}],'poly_ohlc') is None
assert indicator_available(d,[{'name':'v','expr':'vwap()'}],'ohlcv',86400) is None
assert indicator_available(d,[{'name':'v','expr':'obv()'}],'ohlcv') is not None
assert indicator_available(d,[{'name':'v','expr':'close / 0'}],'ohlcv') is None
print('INDICATOR AVAILABILITY CHECK: passed')

base=indicator_available(d,[{'name':'base','expr':'sma(close, 20)'}],'ohlcv')
assert indicator_available(d,[{'name':'derived','expr':'base * 2'}],'ohlcv',60,base) is not None

from app import parse_poly_trades,trade_candles
payload={'data':[{'token_id':'1','timestamp':122,'price':.5,'size':20,'side':'SELL'},{'token_id':'1','timestamp':121,'price':.2,'size':10,'side':'BUY'},{'token_id':'2','timestamp':121,'price':.99,'size':999,'side':'BUY'}]}
bars=trade_candles(parse_poly_trades(payload,200,'1'),'minute',1)
assert len(bars)==1 and bars[0]['volume']==30 and bars[0]['turnover']==12 and bars[0]['delta']==-10
assert bars[0]['volume_complete'] and bars[0]['side_complete']
missing=trade_candles(parse_poly_trades({'data':[{'token_id':'1','timestamp':121,'price':.3}]},200,'1'),'minute',1)
assert not missing[0]['volume_complete'] and missing[0]['turnover'] is None
poly=frame([dict(x,turnover=x['volume']*x['close'],delta=x['volume'],volume_complete=True) for x in rows],allow_zero=True)
assert indicator_available(poly,[{'name':'m','expr':'obv()'}],'poly_ohlcv') is not None
assert indicator_available(poly,[{'name':'v','expr':'cvd()'}],'poly_ohlcv') is not None
assert indicator_available(d,[{'name':'v','expr':'cvd()'}],'ohlcv') is None
print('OHLCV AND SIGNED VOLUME CHECK: passed')

from app import finite_price,ticker_price,outcome_prices
assert ticker_price({'c':['123.45','1']})==123.45
assert ticker_price({}) is None
assert outcome_prices({'outcomePrices':'["0.72","0.28"]'})==[.72,.28]
assert outcome_prices({'outcomePrices':['0','1','NaN','2']})==[0.,1.,None,None]
assert outcome_prices({'outcomePrices':'invalid'})==[]
print('SEARCH PRICE CHECK: passed')

from app import usdc_rates,kraken_result
pairs=[{'id':'USDCUSD','ticker_key':'USDCUSD','base_unit':'USDC','quote_unit':'USD'},{'id':'XBTUSD','ticker_key':'XXBTZUSD','base_unit':'XBT','quote_unit':'USD'},{'id':'ETHUSDC','ticker_key':'ETHUSDC','base_unit':'ETH','quote_unit':'USDC'}]
ticks={'USDCUSD':{'c':['0.98']},'XXBTZUSD':{'c':['98000'],'v':['0','2'],'p':['0','97000']},'ETHUSDC':{'c':['3000']}}
rates=usdc_rates(pairs,ticks)
assert abs(rates['USD']-1/.98)<1e-10
assert abs(kraken_result(pairs[1],ticks,rates)['price']-100000)<1e-8
assert kraken_result(pairs[2],ticks,rates)['price']==3000
assert kraken_result(pairs[1],ticks,{'USDC':1})['price'] is None
print('USDC MARKET RANKING CHECK: passed')

from app import rank_native_usdc
rank_pairs=pairs+[{'id':'SOLUSDC','ticker_key':'SOLUSDC','base_unit':'SOL','quote_unit':'USDC'}]
rank_ticks={**ticks,'ETHUSDC':{'c':['3000'],'v':['0','4'],'p':['0','3000']},'SOLUSDC':{'c':['200'],'v':['0','100'],'p':['0','200']}}
assert [p['id'] for p in rank_native_usdc(rank_pairs,rank_ticks,rates)]==['SOLUSDC','ETHUSDC']
print('NATIVE USDC RANKING CHECK: passed')

import json,struct
from pathlib import Path
from app import app
static=Path(__file__).resolve().parents[1]/'static'
html=(static/'index.html').read_text()
assert '<small>v'+app.version+'</small>' in html and '<footer>' not in html and 'Research workspace' not in html
manifest=json.loads((static/'manifest.webmanifest').read_text())
assert manifest['name']=='MarketLab' and manifest['display']=='standalone'
for n in (192,512):
    p=(static/'icons'/f'icon-{n}.png').read_bytes()
    assert p[:8]==b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',p[16:24])==(n,n)
print('APP HEADER AND LAUNCHER ICON CHECK: passed')

js=(static/'app.js').read_text()
assert 'id="addInd"' not in html and "$('preset').onchange" in js
assert 'lastValue()' not in js and 'Last · current price' not in js and 'openLastEditor' not in js
print('INDICATOR PICKER AND PRICE LINE CHECK: passed')

assert all('id="'+k+'"' not in html for k in ('drawTool','drawColor','drawUndo','drawClear','drawHint','chartRefresh','exportSettings','importSettings','settingsFile'))
assert 'if(!document.hidden' in js and 'function paintDrawings' not in js and 'function beginDrawing' not in js
assert 'Search an event, then choose its outcome.' not in js and 'Drag chart to pan' not in html
assert all('id="'+k+'"' not in html for k in ('refresh','replayToggle','replayPicker','replayControls','freeLayout','resetLayout'))
assert 'function updateDrawingControls()' not in js and 'function startReplay' not in js and 'function wireWindow' not in js
print('SIMPLIFIED CHART UI CHECK: passed')

assert 'function zoomX(' in js and 'function zoomY(' in js and 'pointers.size===2' in js
assert 'touch-action:none' in (static/'style.css').read_text()
print('MOBILE PAN AND ZOOM CHECK: passed')

assert "legacyPeriodVariants=new Set(['ema20','ema50','ema200','sma50','sma200'])" in js
assert 'if(!isCatalogPreset(k)||!isAvailable(k)' in js
print('UNIQUE INDICATOR CATALOG CHECK: passed')

import app as app_module
import inspect
from app import poly_event_url
assert poly_event_url({'events':[{'slug':'example-event'}]})=='https://polymarket.com/event/example-event'
assert poly_event_url({'slug':'unverified-market-slug'}) is None
assert poly_event_url({}, {'slug':'https://evil.example'}) is None
assert 'id="marketLink"' in html and 'function syncMarketLink()' in js
print('POLYMARKET EVENT LINK CHECK: passed')

assert hasattr(app_module.polymarket_ranked,'cache_info') and not hasattr(poly_event_url,'cache_info')
print('EVENT LINK CACHE REGRESSION CHECK: passed')

assert 'function nextQuotePreview(' in js and 'function displayQuoteCandle(' in js
assert 'data=rows;' in js and 'quote_preview:true' in js and 'r.quote_preview?' in js
assert "'quote_bucket':bucket(quote_time,unit,n)" in inspect.getsource(app_module.poly)
print('LIVE QUOTE PREVIEW CHECK: passed')

# Removed strategy workspace must not be reintroduced accidentally.
assert 'id="strategiesToggle"' not in html and 'id="flowIndicatorPanes"' not in html
assert 'strategies.js' not in html and not (static/'strategies.js').exists()
assert not any(getattr(route,'path','').startswith('/api/strategies/') for route in app.routes)
print('RETIRED STRATEGY REMOVAL CHECK: passed')

from app import poly_end_date
assert poly_end_date({'endDate':'2026-12-31T12:00:00Z'})=='2026-12-31T12:00:00+00:00'
assert poly_end_date({'endDateIso':'2026-12-31'})=='2026-12-31'
assert poly_end_date({'endDate':'bad'}) is None and poly_end_date({}) is None
assert 'Timeframe: ' in js and ' · End: ' in js
print('MARKET END DATE CHECK: passed')

assert 'data-block="watch"' in html and 'Your saved markets appear here.' not in js and 'Choose an available indicator.' not in js
assert 'function formatEndDate(value)' in js and 'dateStyle:' not in js
assert 'function normalizedChartOrder(' in js and 'function moveChart(' in js and 'function saveChartOrder(' in js
assert 'p.style.order=String(index*4)' in js and 'mainChartOrder' in html
print('DATE FORMAT AND CHART ORDER CHECK: passed')

assert 'id="latest"' not in html and "$('latest')" not in js
print('LATEST BUTTON REMOVAL CHECK: passed')

assert 'id="saveWatch"' in html and 'id="watchlist"' in html
assert "watch=read('watch',[])" in js and "store('watch',watch)" in js and 'function renderWatch()' in js
assert "const defaults=['market','chart','watch','indicators']" in js
print('WATCHLIST RESTORATION CHECK: passed')

from app import live_poly_quote
from unittest.mock import patch
with patch('app.poly_live_midpoint',return_value=(0.0025,1700000021.25)):
    q=live_poly_quote('123','1')
    assert q['quote']==0.0025 and q['quote_time']==1700000021.25 and q['quote_bucket']==1699999980 and q['live']
assert 'function startQuotePolling()' in js and '1000-(Date.now()-started)' in js
assert 'function stopQuotePolling()' in js and 'liveQuoteStamp' in js
assert 'class="chartright"' in html and 'class="chartidentity"' in html
assert 'indicatorAvailability' not in html and 'indicatorAvailability' not in js
assert 'timeMode=false' in js and 'partialLast=!!j.partial_last' in js
print('INDEPENDENT LIVE QUOTE, UNIFIED CANDLES AND HEADER CHECK: passed')

from app import live_kraken_quote, live_ibkr_quote
with patch('app.kraken_live_ticker',return_value=(12345.0,1700000021.25)), patch('app.kraken_pairs',return_value=[{'id':'BTCUSDC','ticker_key':'BTCUSDC','label':'BTC/USDC','quote_unit':'USDC'}]):
    q=live_kraken_quote('BTCUSDC','1')
    assert q['quote']==12345.0 and q['price_usdc']==12345.0 and q['quote_bucket']==1699999980 and q['live']
with patch.dict('os.environ',{'IBKR_GATEWAY_URL':'https://example.invalid'}), patch('app.requests.get') as request:
    request.return_value.json.return_value=[{'conid':123,'31':'42.5','6509':'RpB'}]
    assert live_ibkr_quote(123,'1')['live']
    request.return_value.json.return_value=[{'conid':123,'31':'42.5','6509':'DpB'}]
    assert not live_ibkr_quote(123,'1')['live']
assert 'function quoteURL(' in js and 'wss://ws.kraken.com/v2' in js and 'wss://ws-subscriptions-clob.polymarket.com/ws/market' in js
assert 'function nextQuotePreview(previous,bucket,stamp,price,maximum=1)' in js
print('UNIFIED PROVIDER QUOTE CHECK: passed')

from app import poly_event_summary,poly_event_contracts,search_poly_events,get_poly_event
sample_event={'id':'123','title':'Example match','slug':'example-match','markets':[{'id':'10','question':'Team A wins?','conditionId':'condition','clobTokenIds':'["111","112"]','outcomes':'["Yes","No"]','outcomePrices':'["0.4","0.6"]'},{'id':'11','question':'Draw?','clobTokenIds':['113','114'],'outcomes':['Yes','No'],'outcomePrices':['0.2','0.8']}]}
assert poly_event_summary(sample_event)['event_id']=='123'
contracts=poly_event_contracts(sample_event)
assert len(contracts)==2 and len(contracts[0]['positions'])==2 and contracts[0]['positions'][1]['id']=='112'
assert contracts[0]['positions'][0]['market_url']=='https://polymarket.com/event/example-match'
with patch('app.get',return_value={'events':[sample_event,sample_event]}):
    assert len(search_poly_events('example'))==1
with patch('app.get',return_value=sample_event):
    assert len(get_poly_event('123')['contracts'])==2
assert 'id="liveStatus"' not in html and "$('liveStatus')" not in js
assert html.index('id="watchlist"')<html.index('id="saveWatch"')
assert 'function searchPolyEvents(' in js and 'function openPolyEvent(' in js and 'function selectPolyPosition(' in js
print('GROUPED EVENT SEARCH, WATCHLIST ORDER AND CLEAN STATUS CHECK: passed')

from app import poly_tradeable
assert not poly_tradeable({'closed':True}) and not poly_tradeable({'acceptingOrders':False}) and not poly_tradeable({'active':False}) and not poly_tradeable({'archived':True})
closed_event={**sample_event,'id':'124','closed':True}
paused_event={**sample_event,'id':'125','markets':[{**sample_event['markets'][0],'acceptingOrders':False}]}
mixed_event={**sample_event,'markets':[sample_event['markets'][0],{**sample_event['markets'][1],'closed':True}]}
assert poly_event_summary(closed_event) is None and not poly_event_contracts(closed_event)
assert len(poly_event_contracts(mixed_event))==1 and not poly_event_contracts(paused_event)
with patch('app.get',return_value={'events':[closed_event,paused_event,mixed_event]}):
    assert [v['event_id'] for v in search_poly_events('example')]==['123']
with patch('app.get',return_value=closed_event):
    assert get_poly_event('124')['contracts']==[]
print('ACTIVE TRADEABLE EVENT SEARCH CHECK: passed')

watch_css=Path('static/style.css').read_text()
assert '.watch{display:flex;flex-direction:column;min-height:0}' in watch_css
assert '.watch #saveWatch{margin-top:auto;flex-shrink:0}' in watch_css
assert 'watchlist:empty+#saveWatch' not in watch_css
print('WATCHLIST BOTTOM ALIGNMENT CHECK: passed')

bar_renderer=next(line for line in js.splitlines() if line.startswith('if(main&&bars){const width='))
assert 'ctx.fillRect(x(i)-width/2,top,width,height)' in bar_renderer
assert 'strokeRect' not in bar_renderer and 'ctx.arc' not in bar_renderer and 'quote_preview' not in bar_renderer
print('UNIFORM CURRENT AND HISTORICAL CANDLE STYLE CHECK: passed')

from app import discovery_config,poly_discovery_contracts,discover_poly,discover_kraken
import json
cfg=json.dumps({'filters':{'volume':10000,'price':[30,50]},'sort':'price','direction':'asc'})
event={**sample_event,'markets':[{**sample_event['markets'][0],'volume24hr':20000,'liquidity':5000,'spread':0.01},{**sample_event['markets'][1],'volume24hr':100}]}
found=poly_discovery_contracts(event,discovery_config(cfg,'polymarket'))
assert len(found)==1 and len(found[0]['positions'])==1 and found[0]['positions'][0]['id']=='111'
with patch('app.get',return_value={'events':[event],'next_cursor':'next'}):
    result=discover_poly('',cfg,'')
    assert result['next_cursor']=='next' and result['items'][0]['match_count']==1
with patch('app.get',return_value={'events':[event],'pagination':{'hasMore':True}}):
    assert discover_poly('example',cfg,'2')['next_cursor']=='3'
with patch('app.get',return_value=event):
    assert len(get_poly_event('123',cfg)['contracts'][0]['positions'])==1
with patch('app.kraken_pairs',return_value=pairs),patch('app.kraken_price_context',return_value=(ticks,rates)):
    result=discover_kraken('',json.dumps({'filters':{'category':'USDC'},'sort':'price','direction':'asc'}))
    assert result and all(x['quote_unit']=='USDC' for x in result)
assert 'id="filtersToggle"' in html and 'id="sortToggle"' in html and 'id="discoverSearch"' in html
assert 'function searchPolyDiscovery(' in js and 'discovery-v1-' in js and 'function discoveryPayload(' in js
print('INDEPENDENT FILTERS AND PAGINATED DISCOVERY CHECK: passed')

assert '.watch:has(#watchlist:empty){align-self:start}' in watch_css
assert '.watch:has(#watchlist:empty) #saveWatch{margin-top:0}' in watch_css
assert html.index('data-block="chart"') < html.index('id="tfToggle"') < html.index('data-block="watch"')
assert html.count('id="interval"') == 1 and html.count('id="tfToggle"') == 1
assert '.charttools>.tfwrap>.tfmenu{position:absolute' in watch_css
print('COMPACT EMPTY WATCHLIST AND CHART TIMEFRAME CHECK: passed')

assert html.count('id="discoverSearch"')==1 and 'id="discoverStop"' not in html and 'discoverStop' not in js
assert "b.textContent=running?'Stop':'Search'" in js
assert "if(discoveryRunning){cancelDiscovery();return}" in js
assert 'function cancelDiscovery(){clearTimeout(searchTimer);++searchId;if(discoveryFlush)discoveryFlush();stopDiscoveryUI();' in js
assert 'setDiscoveryRunning(true);' in js and 'finally{if(gen===searchId)stopDiscoveryUI()}' in js
print('SINGLE SEARCH STOP BUTTON CHECK: passed')

# Verify earliest end excludes overdue/unknown contracts and exposes metrics from one matching contract.
from datetime import datetime, timezone
fixed_now=datetime(2026,12,16,19,tzinfo=timezone.utc).timestamp()
end_cfg=json.dumps({'filters':{'volume':5000,'spread':3},'sort':'end','direction':'asc'})
def dated_market(mid,question,end,volume,spread):
    return {'id':str(mid),'question':question,'endDate':end,'clobTokenIds':[str(mid*10+1),str(mid*10+2)],'outcomes':['Yes','No'],'outcomePrices':['0.4','0.6'],'volume24hr':volume,'spread':spread}
dated={**sample_event,'markets':[dated_market(21,'Overdue','2026-12-15T12:00:00Z',9000,0.01),dated_market(22,'Unknown',None,9500,0.01),dated_market(23,'Later','2026-12-20T12:00:00Z',11000,0.02),dated_market(24,'Nearest','2026-12-17T12:00:00Z',6500,0.03),dated_market(25,'Low volume','2026-12-16T22:00:00Z',4999,0.01),dated_market(26,'Wide spread','2026-12-16T23:00:00Z',9000,0.031)]}
dated_results=poly_discovery_contracts(dated,discovery_config(end_cfg,'polymarket'),fixed_now)
assert [c['question'] for c in dated_results]==['Nearest','Later']
assert dated_results[0]['discovery_metrics']=={'volume24h':6500.0,'spread_cents':3.0,'end_date':'2026-12-17T12:00:00+00:00'}
with patch('app.get',return_value={'events':[dated],'next_cursor':None}),patch('app.time.time',return_value=fixed_now):
    matched=discover_poly('example',end_cfg,'')['items'][0]
    assert matched['match_count']==4 and matched['matching_contract']=='Nearest'
    assert matched['discovery_metrics']==dated_results[0]['discovery_metrics']
    assert matched['sort_value']==dated_results[0]['sort_value']
with patch('app.get',return_value=dated),patch('app.time.time',return_value=fixed_now):
    assert [c['question'] for c in get_poly_event('123',end_cfg)['contracts']]==['Nearest','Later']
assert 'discoveryMetricsLine(event.discovery_metrics)' in js and 'discoveryMetricsLine(m.discovery_metrics)' in js
print('FUTURE END SORT AND MATCHED CONTRACT METRICS CHECK: passed')

# Batches follow every opaque cursor without dropping events; failed pages retain their cursor.
with patch('app.get',side_effect=[{'events':[dated],'next_cursor':'cursor-A'},{'events':[{**dated,'id':'124'}],'next_cursor':'cursor-B'},{'events':[{**dated,'id':'125'}],'next_cursor':None}]) as upstream,patch('app.time.time',return_value=fixed_now):
    batch_result=discover_poly('',json.dumps({'filters':{'volume':5000,'spread':3},'sort':'name','direction':'asc'}),'',4)
    assert batch_result['pages']==3 and batch_result['scanned']==3 and batch_result['next_cursor'] is None
    assert {x['event_id'] for x in batch_result['items']}=={'123','124','125'}
    assert 'after_cursor' not in upstream.call_args_list[0].args[1]
    assert upstream.call_args_list[1].args[1]['after_cursor']=='cursor-A'
    assert upstream.call_args_list[2].args[1]['after_cursor']=='cursor-B'
with patch('app.get',side_effect=[{'events':[dated],'next_cursor':'retry-me'},RuntimeError('network')]),patch('app.time.time',return_value=fixed_now):
    batch_result=discover_poly('',json.dumps({'filters':{'volume':5000,'spread':3},'sort':'name','direction':'asc'}),'',4)
    assert batch_result['pages']==1 and batch_result['next_cursor']=='retry-me' and batch_result['page_error']
    assert batch_result['items'][0]['event_id']=='123'
with patch('app.get',side_effect=[{'events':[event],'pagination':{'hasMore':True}},{'events':[{**event,'id':'126'}],'pagination':{'hasMore':False}}]) as upstream:
    result=discover_poly('example',cfg,'2',4)
    assert result['pages']==2 and result['next_cursor'] is None and len(result['items'])==2
    assert upstream.call_args_list[1].args[1]['page']==3
assert "batch:first?'1':'8'" in js and 'controller.signal' in js and 'if(first||data.items.length)showDiscoveryEvents' in js
print('BATCHED DISCOVERY AND CURSOR CONTINUITY CHECK: passed')

# API-level end-date ordering, cursor continuity, event grouping and regression detection.
def with_parent(m,eid):
    return {**m,'events':[{'id':str(eid),'title':'Event '+str(eid),'slug':'event-'+str(eid)}]}
early=with_parent(dated_market(31,'Earliest','2026-12-17T12:00:00Z',6500,.03),123)
later=with_parent(dated_market(32,'Later same event','2026-12-19T12:00:00Z',9000,.01),123)
other=with_parent(dated_market(33,'Other event','2026-12-18T12:00:00Z',7500,.02),124)
low=with_parent(dated_market(34,'Below volume','2026-12-16T22:00:00Z',4999,.01),125)
with patch('app.get',side_effect=[{'markets':[low,early],'next_cursor':'A'},{'markets':[other,later],'next_cursor':None}]) as upstream,patch('app.time.time',return_value=fixed_now):
    first=discover_poly('',end_cfg,'',1)
    second=discover_poly('',end_cfg,first['next_cursor'],1)
    assert first['scan_unit']=='contracts' and first['scanned']==2 and first['items'][0]['event_id']=='123'
    assert [v['event_id'] for v in second['items']]==['124','123']
    assert upstream.call_args_list[0].args[0].endswith('/markets/keyset')
    params=upstream.call_args_list[0].args[1]
    assert params['order']=='endDate' and params['ascending']=='true' and params['end_date_min']=='2026-12-16T19:00:00+00:00'
    assert upstream.call_args_list[1].args[1]['after_cursor']=='A'
    assert upstream.call_args_list[1].args[1]['end_date_min']==params['end_date_min']
with patch('app.get',side_effect=[{'markets':[early],'next_cursor':'A'},{'markets':[other,later],'next_cursor':None}]),patch('app.time.time',return_value=fixed_now):
    combined=discover_poly('',end_cfg,'',4)
    assert [v['event_id'] for v in combined['items']]==['123','124']
    assert combined['items'][0]['matching_contract']=='Earliest' and combined['items'][0]['match_count']==4
with patch('app.get',side_effect=[{'markets':[later],'next_cursor':'A'},{'markets':[early],'next_cursor':None}]),patch('app.time.time',return_value=fixed_now):
    partial=discover_poly('',end_cfg,'',4)
    assert partial['pages']==1 and partial['page_error']=='Polymarket returned non-ascending end dates'
    assert partial['items'][0]['matching_contract']=='Later same event'
with patch('app.get',return_value={'markets':[dated_market(35,'Standalone','2026-12-17T12:00:00Z',6000,.02)]}),patch('app.time.time',return_value=fixed_now):
    assert discover_poly('',end_cfg,'')['items'][0]['event_id']=='m-35'
with patch('app.get',return_value=dated_market(35,'Standalone','2026-12-17T12:00:00Z',6000,.02)),patch('app.time.time',return_value=fixed_now):
    assert len(get_poly_event('m-35',end_cfg)['contracts'])==1
assert 'mergeDiscoveryEvent(found.get(item.event_id),item)' in js
print('UPSTREAM MARKET END ORDER AND GROUPED CURSOR CHECK: passed')

# Speed optimizations preserve exact matches and skip decoding rejected markets.
from app import poly_discovery_prefilter,poly_discovery_spread,poly_discovery_volume
cfg_fast=discovery_config(end_cfg,'polymarket')
assert poly_discovery_prefilter(early,cfg_fast,fixed_now,fixed_now+86400)
assert not poly_discovery_prefilter(low,cfg_fast,fixed_now,fixed_now+86400)
assert poly_discovery_spread({'bestBid':0.47,'bestAsk':0.50})==3.0
assert poly_discovery_volume({'volumeNum':100000}) is None
assert not poly_discovery_prefilter({'volumeNum':100000,'spread':.01},cfg_fast,fixed_now,fixed_now+86400)
from app import poly_discovery_contracts as full_match
with patch('app.get',return_value={'markets':[low,early]}),patch('app.time.time',return_value=fixed_now),patch('app.poly_discovery_contracts',wraps=full_match) as matcher:
    fast=discover_poly('',end_cfg,'',8)
    assert fast['scanned']==2 and fast['items'][0]['event_id']=='123' and matcher.call_count==1
pages=[{'markets':[with_parent(dated_market(100+i,'Match '+str(i),'2026-12-17T12:00:00Z',6500,.02),100+i)],'next_cursor':str(i+1) if i<7 else None} for i in range(8)]
with patch('app.get',side_effect=pages),patch('app.time.time',return_value=fixed_now):
    fast=discover_poly('',end_cfg,'',8)
    assert fast['pages']==8 and fast['scanned']==8 and len(fast['items'])==8 and fast['next_cursor'] is None
assert 'rendered=new Map()' in js and 'entry.signature!==signature' in js and 'root.insertBefore(entry.node,anchor)' in js
print('FAST PREFILTER EIGHT-PAGE BATCH AND REUSED RESULT ROWS CHECK: passed')

# Parallel date ranges cover the entire future with no duplicate boundary matches.
from app import discover_poly_parallel,discovery_windows,poly_market_discovery_page
from datetime import datetime,timezone
import time as test_clock
from concurrent.futures import ThreadPoolExecutor
windows=discovery_windows(fixed_now,cfg_fast)
assert len(windows)==4 and windows[0][0]==fixed_now and windows[-1][1] is None
assert all(windows[i][1]==windows[i+1][0] and not windows[i][2] for i in range(3))
limited=discovery_windows(fixed_now,discovery_config(json.dumps({'filters':{'end':1},'sort':'end','direction':'asc'}),'polymarket'))
assert len(limited)==2 and limited[-1][1]==fixed_now+86400 and limited[-1][2]
# Mock identical upstream data with inclusive endpoint bounds and opaque pagination.
catalog=[]
for i,offset in enumerate([3600,21600,30000,86400,90000,604800,700000]):
    when=datetime.fromtimestamp(fixed_now+offset,timezone.utc).isoformat()
    catalog.append(with_parent(dated_market(200+i,'Range '+str(i),when,6500,.02),200+i))
def fake_page(url,params):
    test_clock.sleep(.035)
    lower=datetime.fromisoformat(params['end_date_min']).timestamp()
    upper=datetime.fromisoformat(params['end_date_max']).timestamp() if 'end_date_max' in params else float('inf')
    rows=[m for m in catalog if lower<=datetime.fromisoformat(m['endDate']).timestamp()<=upper]
    index=int(params.get('after_cursor','0'))
    return {'markets':rows[index:index+1],'next_cursor':str(index+1) if index+1<len(rows) else None}
with patch('app.get',side_effect=fake_page),patch('app.time.time',return_value=fixed_now):
    start=test_clock.perf_counter()
    sequential=[]
    for window in windows:
        cursor=''
        while cursor is not None:
            rows,cursor,count=poly_market_discovery_page(cfg_fast,cursor,fixed_now,window,fixed_now)
            sequential.extend(rows)
    serial_time=test_clock.perf_counter()-start
    start=test_clock.perf_counter()
    state='';parallel=[];scanned=0
    while state is not None:
        result=discover_poly_parallel(end_cfg,state,8)
        assert not result['page_error']
        parallel.extend(item for lane in result['lanes'] for item in lane['items'])
        scanned+=result['scanned'];state=result['next_state']
    parallel_time=test_clock.perf_counter()-start
    assert len(sequential)==len(parallel)==scanned==7
    assert sorted(x['event_id'] for x in sequential)==sorted(x['event_id'] for x in parallel)
    print(f'PARALLEL MOCK BENCHMARK (7 contracts, 35ms simulated page latency): sequential={serial_time:.3f}s parallel={parallel_time:.3f}s speedup={serial_time/parallel_time:.2f}x')
assert 'discoveryFlush=()=>publish(true)' in js and 'if(!all&&!completed[i])break' in js
print('PARALLEL DATE WINDOW COVERAGE AND ORDER CHECK: passed')
