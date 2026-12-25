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
assert '<div class="brand">Market<span>Lab</span></div>' in html and '<footer>' not in html and 'Research workspace' not in html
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
sample_event={'id':'123','title':'Example match','slug':'example-match','markets':[{'id':'10','acceptingOrders':True,'question':'Team A wins?','conditionId':'condition','clobTokenIds':'["111","112"]','outcomes':'["Yes","No"]','outcomePrices':'["0.4","0.6"]'},{'id':'11','acceptingOrders':True,'question':'Draw?','clobTokenIds':['113','114'],'outcomes':['Yes','No'],'outcomePrices':['0.2','0.8']}]}
assert poly_event_summary(sample_event)['event_id']=='123'
contracts=poly_event_contracts(sample_event)
assert len(contracts)==2 and len(contracts[0]['positions'])==2 and contracts[0]['positions'][1]['id']=='112'
assert contracts[0]['positions'][0]['market_url']=='https://polymarket.com/event/example-match'
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'events':[sample_event,sample_event]}):
    assert len(search_poly_events('example'))==1
with patch('app._poly_page_cache', {}), patch('app.get',return_value=sample_event):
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
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'events':[closed_event,paused_event,mixed_event]}):
    assert [v['event_id'] for v in search_poly_events('example')]==['123']
with patch('app._poly_page_cache', {}), patch('app.get',return_value=closed_event):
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
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'events':[event],'next_cursor':'next'}):
    result=discover_poly('',cfg,'')
    assert result['next_cursor']=='next' and result['items'][0]['match_count']==1
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'events':[event],'pagination':{'hasMore':True}}):
    assert discover_poly('example',cfg,'2')['next_cursor']=='3'
with patch('app._poly_page_cache', {}), patch('app.get',return_value=event):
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
assert 'function cancelDiscovery(){window.marketlabAutomation?.stopManual();clearTimeout(searchTimer);++searchId;stopDiscoveryUI();' in js
assert 'setDiscoveryRunning(true);' in js and 'finally{if(gen===searchId){activeKaggleJob=null;window.marketlabAutomation?.stopManual();stopDiscoveryUI()}}' in js
print('SINGLE SEARCH STOP BUTTON CHECK: passed')

# Verify earliest end excludes overdue/unknown contracts and exposes metrics from one matching contract.
from datetime import datetime, timezone
fixed_now=datetime(2026,12,16,19,tzinfo=timezone.utc).timestamp()
end_cfg=json.dumps({'filters':{'volume':5000,'spread':3},'sort':'end','direction':'asc'})
def dated_market(mid,question,end,volume,spread):
    return {'id':str(mid),'acceptingOrders':True,'question':question,'endDate':end,'clobTokenIds':[str(mid*10+1),str(mid*10+2)],'outcomes':['Yes','No'],'outcomePrices':['0.4','0.6'],'volume24hr':volume,'spread':spread}
dated={**sample_event,'markets':[dated_market(21,'Overdue','2026-12-15T12:00:00Z',9000,0.01),dated_market(22,'Unknown',None,9500,0.01),dated_market(23,'Later','2026-12-20T12:00:00Z',11000,0.02),dated_market(24,'Nearest','2026-12-17T12:00:00Z',6500,0.03),dated_market(25,'Low volume','2026-12-16T22:00:00Z',4999,0.01),dated_market(26,'Wide spread','2026-12-16T23:00:00Z',9000,0.031)]}
dated_results=poly_discovery_contracts(dated,discovery_config(end_cfg,'polymarket'),fixed_now)
assert [c['question'] for c in dated_results]==['Nearest','Later']
assert {k:v for k,v in dated_results[0]['discovery_metrics'].items() if k not in ('category','liquidity','change','start_date','start_source','notification_status','live_capable','effective_end_time','game_start_time')}=={'volume24h':6500.0,'spread_cents':3.0,'end_date':'2026-12-17T12:00:00+00:00'}
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'events':[dated],'next_cursor':None}),patch('app.time.time',return_value=fixed_now):
    matched=discover_poly('example',end_cfg,'')['items'][0]
    assert matched['match_count']==4 and matched['matching_contract']=='Nearest'
    assert matched['discovery_metrics']==dated_results[0]['discovery_metrics']
    assert matched['sort_value']==dated_results[0]['sort_value']
with patch('app._poly_page_cache', {}), patch('app.get',return_value=dated),patch('app.time.time',return_value=fixed_now):
    assert [c['question'] for c in get_poly_event('123',end_cfg)['contracts']]==['Nearest','Later']
assert 'discoveryMetricsLine(discoveryEventMetrics(event),' in js and 'discoveryMetricsLine(m.discovery_metrics,' in js
assert dated_results[0]['discovery_metrics']['notification_status']=='Active'
assert dated_results[0]['discovery_metrics']['effective_end_time']==1797508800
assert dated_results[0]['discovery_metrics']['live_capable'] is False
from automation import notification_for_metrics
assert notification_for_metrics({'notification_status':'Overdue'},fixed_now)['ready']
assert notification_for_metrics({'notification_status':'Awaiting Resolution'},fixed_now)['ready']
assert notification_for_metrics({'notification_status':'Active','live_capable':True},fixed_now) is None
assert notification_for_metrics({'notification_status':'Live','sport_label':'Football','sports_initial':{'period':'2H','elapsed':'85'}},fixed_now)['ready']
assert notification_for_metrics({'notification_status':'Live','sport_label':'Football','sports_initial':{'period':'2H','elapsed':'70'}},fixed_now) is None
print('FUTURE END SORT AND MATCHED CONTRACT METRICS CHECK: passed')

# Every request reads exactly one upstream page. Opaque cursor continues on the next request.
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[{'events':[event],'next_cursor':'next-page'},{'events':[{**event,'id':'126'}],'next_cursor':None}]) as upstream:
    first=discover_poly('',cfg,'')
    second=discover_poly('',cfg,first['next_cursor'])
    assert first['pages']==second['pages']==1 and first['scanned']==second['scanned']==1
    assert upstream.call_args_list[1].args[1]['after_cursor']=='next-page'
    assert second['next_cursor'] is None
with patch('app._poly_page_cache', {}), patch('app.get') as upstream:
    try:discover_poly('',cfg,'',8)
    except Exception as exc:assert exc.status_code==400
    else:raise AssertionError('Multiple pages per request accepted')
    upstream.assert_not_called()
assert 'controller.signal' in js and 'if(first||data.items.length)showDiscoveryEvents' in js
print('SINGLE PAGE AND CURSOR CONTINUITY CHECK: passed')

# API-level end-date ordering, cursor continuity, event grouping and regression detection.
def with_parent(m,eid):
    return {**m,'events':[{'id':str(eid),'title':'Event '+str(eid),'slug':'event-'+str(eid)}]}
early=with_parent(dated_market(31,'Earliest','2026-12-17T12:00:00Z',6500,.03),123)
later=with_parent(dated_market(32,'Later same event','2026-12-19T12:00:00Z',9000,.01),123)
other=with_parent(dated_market(33,'Other event','2026-12-18T12:00:00Z',7500,.02),124)
low=with_parent(dated_market(34,'Below volume','2026-12-16T22:00:00Z',4999,.01),125)
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[{'markets':[low,early],'next_cursor':'A'},{'markets':[other,later],'next_cursor':None}]) as upstream,patch('app.time.time',return_value=fixed_now):
    first=discover_poly('',end_cfg,'',1)
    second=discover_poly('',end_cfg,first['next_cursor'],1)
    assert first['scan_unit']=='contracts' and first['scanned']==2 and first['items'][0]['event_id']=='123'
    assert [v['event_id'] for v in second['items']]==['124','123']
    assert upstream.call_args_list[0].args[0].endswith('/markets/keyset')
    params=upstream.call_args_list[0].args[1]
    assert params=={'closed':'false','limit':100,'order':'endDate','ascending':'true'}
    assert upstream.call_args_list[1].args[1]['after_cursor']=='A'
    assert upstream.call_args_list[1].args[1]=={**params,'after_cursor':'A'}
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[{'markets':[later],'next_cursor':'A'},{'markets':[early],'next_cursor':None}]),patch('app.time.time',return_value=fixed_now):
    first=discover_poly('',end_cfg,'')
    try:discover_poly('',end_cfg,first['next_cursor'])
    except Exception as exc:assert exc.status_code==502 and exc.detail=='Polymarket returned non-ascending end dates'
    else:raise AssertionError('Non-ascending page accepted')
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'markets':[dated_market(35,'Standalone','2026-12-17T12:00:00Z',6000,.02)]}),patch('app.time.time',return_value=fixed_now):
    assert discover_poly('',end_cfg,'')['items'][0]['event_id']=='m-35'
with patch('app._poly_page_cache', {}), patch('app.get',return_value=dated_market(35,'Standalone','2026-12-17T12:00:00Z',6000,.02)),patch('app.time.time',return_value=fixed_now):
    assert len(get_poly_event('m-35',end_cfg)['contracts'])==1
assert 'mergeDiscoveryEvent(found.get(key),item,config)' in js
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
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'markets':[low,early]}),patch('app.time.time',return_value=fixed_now),patch('app.poly_discovery_contracts',wraps=full_match) as matcher:
    fast=discover_poly('',end_cfg,'')
    assert fast['scanned']==2 and fast['items'][0]['event_id']=='123' and matcher.call_count==1
assert 'rendered=new Map()' in js and 'entry.signature!==signature' in js and 'root.insertBefore(entry.node,anchor)' in js
print('FAST PREFILTER AND REUSED RESULT ROWS CHECK: passed')

# End in UI hours, backend days for compatibility. Fix the upper endpoint across all pages.
end72=json.dumps({'filters':{'end':3,'volume':5000,'spread':3},'sort':'end','direction':'asc'})
at_limit=with_parent(dated_market(41,'Exactly 72 hours','2026-12-19T19:00:00Z',7000,.02),141)
over_limit=with_parent(dated_market(42,'After cutoff','2026-12-19T19:00:01Z',7000,.02),142)
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[{'markets':[early],'next_cursor':'A'},{'markets':[at_limit,over_limit],'next_cursor':'B'}]) as upstream:
    with patch('app.time.time',return_value=fixed_now):
        first=discover_poly('',end72,'')
    with patch('app.time.time',return_value=fixed_now+300):
        second=discover_poly('',end72,first['next_cursor'])
    assert [v['event_id'] for v in second['items']]==['141'] and second['next_cursor'] is None
    params1=upstream.call_args_list[0].args[1];params2=upstream.call_args_list[1].args[1]
    assert params1=={'closed':'false','limit':100,'order':'endDate','ascending':'true'}
    assert params2=={**params1,'after_cursor':'A'}
end12=json.dumps({'filters':{'end':.5},'sort':'end','direction':'asc'})
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'markets':[]}) as upstream,patch('app.time.time',return_value=fixed_now):
    discover_poly('',end12,'')
    assert not {'end_date_min','end_date_max','liquidity_num_min'} & upstream.call_args.args[1].keys()
assert "end:['End','number','Within (hours)',2]" not in js and "change:['Price change 24h'" not in js and 'Maximum (%) — optional' in js and "remaining_hours:['Time Remaining','number','Within (hours)',24]" not in js and "time_remaining:'Time Remaining'" not in js and "end:'End'" not in js and 'Number(v)/24' in js
assert 'discover-parallel' not in js and 'discover-parallel' not in Path('app.py').read_text()
assert 'batch:first' not in js and 'Math.max(0,Math.max(650,Number(data.delay_ms)||650)-' in js
print('SINGLE STREAM, CUSTOM END HOURS AND FIXED CUTOFF CHECK: passed')

# Multi-level sorting, mixed directions, null-last, and best grouped representative.
from app import discovery_sort,merge_market_discovery,discovery_market_mode
multi=json.dumps({'filters':{'end':3,'volume':5000,'spread':3},'sorts':[{'key':'end','direction':'asc'},{'key':'volume','direction':'desc'},{'key':'spread','direction':'asc'}]})
rules=discovery_config(multi,'polymarket')
assert rules['sort']=='end' and rules['direction']=='asc'
assert discovery_market_mode('',rules)
assert [v['id'] for v in discovery_sort([{'id':'missing','sort_values':[1,None,0]},{'id':'wide','sort_values':[1,6000,3]},{'id':'tight','sort_values':[1,6000,1]},{'id':'high','sort_values':[1,9000,3]},{'id':'later','sort_values':[2,20000,0]}],rules)]==['high','tight','wide','missing','later']
same_early=with_parent(dated_market(61,'Higher volume same date','2026-12-17T12:00:00Z',9500,.03),123)
same_tight=with_parent(dated_market(62,'Tighter same date','2026-12-17T12:00:00Z',9500,.01),123)
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[{'markets':[early],'next_cursor':'A'},{'markets':[same_early,same_tight,other],'next_cursor':None}]),patch('app.time.time',return_value=fixed_now):
    first=discover_poly('',multi,'')
    second=discover_poly('',multi,first['next_cursor'])
    merged=merge_market_discovery(first['items'][0],second['items'][0],rules)
    assert merged['matching_contract']=='Tighter same date' and merged['match_count']==6
    assert merged['sort_values'][1:]==[9500.0,1.0]
volume_first=json.dumps({'filters':{'end':3},'sorts':[{'key':'volume','direction':'desc'},{'key':'end','direction':'asc'}]})
assert discovery_market_mode('',discovery_config(volume_first,'polymarket'))
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'markets':[early,other,same_early]}) as upstream,patch('app.time.time',return_value=fixed_now):
    # Dates in API order; sorting by volume takes place locally.
    upstream.return_value={'markets':[early,same_early,other]}
    ranked=discover_poly('',volume_first,'')['items']
    assert ranked[0]['event_id']=='123' and ranked[0]['matching_contract']=='Higher volume same date'
    assert not {'end_date_min','end_date_max','liquidity_num_min'} & upstream.call_args.args[1].keys()
for bad in [[{'key':'end','direction':'asc'},{'key':'end','direction':'desc'}],[],[{'key':'not-real','direction':'asc'}]]:
    try:discovery_config(json.dumps({'sorts':bad}),'polymarket')
    except Exception as exc:assert exc.status_code==400
    else:raise AssertionError('Invalid sort list accepted')
krules=discovery_config(json.dumps({'sorts':[{'key':'spread','direction':'asc'},{'key':'volume','direction':'desc'}]}),'kraken')
assert len(krules['sorts'])==2
assert 'id="sortRows"' in html and 'id="addSort"' in html and 'function compareDiscovery(' in js and 'Then by' in js
print('MULTI-CRITERIA SORT, PRIORITY AND GROUP MERGE CHECK: passed')

# API-only sort: all requested fields go upstream with one shared direction, no local reorder.
from app import poly_api_sort_vector,poly_api_order_compare,POLY_API_SORT
api_cfg=json.dumps({'api_order':True,'filters':{'end':3},'sorts':[{'key':'end','direction':'asc'},{'key':'volume','direction':'asc'}]})
# Same date: low volume first as API orders it. Next page must continue that ordering.
same_low=with_parent(dated_market(81,'Low first','2026-12-17T12:00:00Z',1000,.02),181)
same_high=with_parent(dated_market(82,'High second','2026-12-17T12:00:00Z',9000,.02),182)
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[{'markets':[same_low],'next_cursor':'A'},{'markets':[same_high,other],'next_cursor':None}]) as upstream,patch('app.time.time',return_value=fixed_now):
    first=discover_poly('',api_cfg,'')
    second=discover_poly('',api_cfg,first['next_cursor'])
    assert [v['event_id'] for v in first['items']+second['items']]==['181','182','124']
    assert upstream.call_args_list[0].args[1]['order']=='endDate,volume24hr'
    assert upstream.call_args_list[1].args[1]['ascending']=='true'
    assert upstream.call_args_list[1].args[1]['after_cursor']=='A'
    assert not {'end_date_min','end_date_max','liquidity_num_min'} & upstream.call_args_list[1].args[1].keys()
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'markets':[same_high,same_low]}),patch('app.time.time',return_value=fixed_now):
    try:discover_poly('',api_cfg,'')
    except Exception as exc:assert exc.status_code==502 and exc.detail=='Polymarket returned inconsistent API ordering'
    else:raise AssertionError('Ignored secondary API criterion accepted')
api_volume=json.dumps({'api_order':True,'filters':{'end':3},'sorts':[{'key':'volume','direction':'desc'},{'key':'total','direction':'desc'}]})
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'markets':[dict(same_high,volumeNum=40000),dict(same_low,volumeNum=20000)]}) as upstream,patch('app.time.time',return_value=fixed_now):
    assert [v['event_id'] for v in discover_poly('',api_volume,'')['items']]==['182','181']
    assert upstream.call_args.args[1]['order']=='volume24hr,volume'
    assert upstream.call_args.args[1]['ascending']=='false'
try:discovery_config(json.dumps({'api_order':True,'sorts':[{'key':'end','direction':'asc'},{'key':'volume','direction':'desc'}]}),'polymarket')
except Exception as exc:assert exc.status_code==400
else:raise AssertionError('Mixed direction accepted')
assert 'ordered=sortFoundResults(config.api_order?items:sortDiscovery(items,config))' in js
assert 'const representative=config.api_order?old:' in js
assert 'api_order:discoverySource' in js and 'apiSortDirection' in html
print('UPSTREAM-ONLY MULTI-FIELD SORT AND API ORDER PRESERVATION CHECK: passed')

assert 'allowedPolyOrder' in js and 'extensions.length' in js and 'const verifiedPolyCombos=verifiedPolySorts.map(k=>[k])' in js
print('VERIFIED SINGLE CRITERION UI CHECK: passed')

assert "return {filters:{}" in js and 'discovery-end48-migrated' in js
end48=json.dumps({'api_order':True,'filters':{'end':2},'sorts':[{'key':'end','direction':'asc'}]})
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'markets':[]}) as upstream,patch('app.time.time',return_value=fixed_now):
    discover_poly('',end48,'')
    assert not {'end_date_min','end_date_max','liquidity_num_min'} & upstream.call_args.args[1].keys()
print('48-HOUR DEFAULT AND API CUTOFF CHECK: passed')

# Named search respects filters and never scans the global discovery universe or matches contract-only words.
named_event={**sample_event,'id':'901','title':'Example High match','markets':[{**sample_event['markets'][0],'endDate':'2030-01-01T00:00:00Z'},{**sample_event['markets'][1],'closed':True}]}
wrong_title={**named_event,'id':'902','title':'Other event','markets':[{**named_event['markets'][0],'question':'Example High match'}]}
closed_named={**named_event,'id':'903','closed':True}
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[{'events':[wrong_title,closed_named],'pagination':{'hasMore':True}},{'events':[named_event],'pagination':{'hasMore':False}}]) as upstream:
    first=discover_poly('EXAMPLE high',end48,'')
    assert first['items']==[] and first['next_cursor']=='2' and first['scan_unit']=='events'
    second=discover_poly('EXAMPLE high',end48,first['next_cursor'])
    assert second['items']==[] and second['next_cursor'] is None
    assert all(c.args[0].endswith('/public-search') and c.args[1]['q']=='EXAMPLE high' and 'end_date_max' not in c.args[1] for c in upstream.call_args_list)
assert 'Find an event' not in html and 'aria-label="Source"' in html
assert "if(s==='polymarket')return searchPolyDiscovery(q,gen)" in js and "eventPayload=payload" in js
print('EXPLICIT EVENT TITLE SEARCH AND EMPTY GENERAL DISCOVERY CHECK: passed')

# Exact slug grouping and sibling outcome deduplication.
original_market={**sample_event['markets'][0],'endDate':'2026-12-17T12:00:00Z','volume24hr':10000}
playing={**sample_event,'markets':[original_market]}
main_game={**playing,'id':'950','slug':'atp-alpha-beta-2026-12-16','title':'Alpha vs Beta','gameId':'game-1'}
more_game={**main_game,'id':'951','slug':main_game['slug']+'-more-markets','title':'Alpha vs Beta - More Markets','markets':[main_game['markets'][0],{**main_game['markets'][0],'id':'11','clobTokenIds':['113','114'],'question':'Total games?'}]}
another_game={**main_game,'id':'952','slug':'atp-alpha-beta-2026-12-17'}
assert poly_event_summary(main_game)['group_key']==poly_event_summary(more_game)['group_key']
assert poly_event_summary(more_game)['label']=='Alpha vs Beta'
assert poly_event_summary(another_game)['group_key']!=poly_event_summary(main_game)['group_key']
for start,other in [(main_game,more_game),(more_game,main_game)]:
    with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[start,other]) as upstream:
        grouped=get_poly_event(start['id'],grouped=True)
        assert not grouped['partial_related']
        assert grouped['label']=='Alpha vs Beta'
        assert [p['id'] for c in grouped['contracts'] for p in c['positions']]==['111','112','113','114']
        assert upstream.call_args_list[1].args[0].endswith('/events/slug/'+other['slug'])
        assert grouped['contracts'][1]['positions'][0]['market_url'].endswith(more_game['slug'])
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[main_game,{**more_game,'gameId':'unrelated'}]):
    assert get_poly_event('950',grouped=True)['partial_related']
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[main_game,RuntimeError('upstream unavailable')]):
    partial=get_poly_event('950',grouped=True)
    assert partial['partial_related'] and len(partial['contracts'])==1
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=[main_game,more_game]),patch('app.time.time',return_value=fixed_now):
    assert len(get_poly_event('950',end48,grouped=True)['contracts'])==0
assert 'function discoveryEventKey(event)' in js and 'found.set(key,mergeDiscoveryEvent' in js and "grouped:'true'" in js
print('MORE MARKETS EXACT EVENT GROUPING, SIBLING LOOKUP AND OUTCOME DEDUPLICATION CHECK: passed')

assert "const verifiedPolySorts=['volume','liquidity','end']" in js
print('PERSIST THREE SORT OPTIONS CHECK: passed')

# Source category is visible in discovery and contract metadata without changing filters.
from app import discovery_category_label,CATEGORY_ALIASES
categories=list(CATEGORY_ALIASES)+['weather','world','other']
pending=[{**playing,'category':category,'tags':[{'slug':category}]} for category in categories]
for category,event in zip(categories,pending):
    label=discovery_category_label(event)
    assert label.casefold()==category
    assert poly_event_summary(event)['category']==label
    cfg=discovery_config(json.dumps({'api_order':True,'filters':{},'sort':'end','direction':'asc'}),'polymarket')
    assert poly_discovery_contracts(event,cfg,fixed_now)[0]['discovery_metrics']['category']==label
assert discovery_category_label({'tags':[{'slug':'politics'},{'label':'Crypto'}]})=='Politics / Crypto'
assert discovery_category_label({}, {'category':'technology'})=='Technology'
assert discovery_category_label({})=='Unknown'
assert "metrics.category||'Unknown'" in js and "'Category: '" not in js
print('SOURCE CATEGORY LABEL IN EVENT AND MARKET DISCOVERY CHECK: passed')

# Rollback: original market API endDate sorting ignores event lifecycle and sports durations.
assert 'event_end_sort' not in js and 'Estimated end:' not in js
from app import poly_api_discovery_page
market1={**dated_market(71,'Earlier','2026-12-17T08:00:00Z',10000,.01),'events':[{'id':'971','title':'Example non-live','live':False,'ended':True}]}
market2={**dated_market(72,'Later','2026-12-17T12:00:00Z',10000,.01),'events':[{'id':'972','title':'Example live','live':True,'startTime':'2026-12-16T18:00:00Z'}]}
with patch('app._poly_page_cache', {}), patch('app.get',return_value={'markets':[market1,market2]} ) as upstream,patch('app.time.time',return_value=fixed_now):
    page=discover_poly('',end48,'')
    assert [e['event_id'] for e in page['items']]==['972']
    assert page['scan_unit']=='contracts' and page['items'][0]['discovery_metrics']['end_date']=='2026-12-17T12:00:00+00:00'
    assert upstream.call_args.args[0].endswith('/markets/keyset') and upstream.call_args.args[1]['order']=='endDate'
    assert not {'live','start_time_min','start_time_max'} & set(upstream.call_args.args[1])
    assert all(not {'event_status','estimated_end','expected_end'} & set(e['discovery_metrics']) for e in page['items'])
print('ORIGINAL API ENDDATE SORT RESTORED CHECK: passed')

# Category enrichment does not influence market selection, native ordering, or filter thresholds.
from app import poly_source_category,poly_category_lookup,enrich_poly_categories
assert poly_source_category([{'label':'Weather','slug':'weather'},{'label':'Daily','slug':'daily'}])=='Weather'
assert poly_source_category([{'label':'Olympics','slug':'olympics'}])=='Olympics'
assert poly_source_category([{'label':'Hide From New','slug':'hide-from-new'}])=='Unknown'
poly_category_lookup.cache_clear()
with patch('app._poly_page_cache', {}), patch('app.get',side_effect=lambda url,params=None: {'markets':[market1,market2]} if url.endswith('/markets/keyset') else [{'label':'Politics','slug':'politics'}] if url.endswith('/971/tags') else [{'label':'Sports','slug':'sports'}]),patch('app.time.time',return_value=fixed_now):
    enriched=discover_poly('',end48,'',include_categories=True)
    assert [e['event_id'] for e in enriched['items']]==['972']
    assert [e['discovery_metrics']['category'] for e in enriched['items']]==['Sports']
    assert [e['sort_value'] for e in enriched['items']]==[e['sort_value'] for e in page['items']]
poly_category_lookup.cache_clear()
assert "include_categories:'true'" in js
print('SOURCE TAG ENRICHMENT AND UNCHANGED NATIVE END ORDER CHECK: passed')

# Separate lifecycle sort, preserving native End behavior.
from app import poly_end_priority
base={'closed':False,'acceptingOrders':True,'endDate':'2026-12-17T08:00:00Z'}
from app import discovery_time
now=discovery_time('2026-12-17T00:00:00Z')
priorities=[poly_end_priority({'ended':True},base,now,1),poly_end_priority({'live':True},dict(base,endDate='2026-12-16T08:00:00Z'),now,1),poly_end_priority({},dict(base,endDate='2026-12-16T08:00:00Z'),now,1),poly_end_priority({},base,now,1)]
assert priorities[0] is None and priorities[2] is None
assert [p[1] for p in priorities if p is not None]==['Live','Active']
assert priorities[1][0]<priorities[3][0]
assert poly_end_priority({},dict(base,acceptingOrders=False),now,1) is None
assert poly_end_priority({},dict(base,endDate='2026-12-20T08:00:00Z'),now,1) is None
cfg=discovery_config(json.dumps({'sort':'end_priority','direction':'asc','filters':{'end':1}}),'polymarket')
assert not discovery_market_mode('',cfg)
print('END PRIORITY LIFECYCLE CHECK: passed')

assert "document.addEventListener('click',e=>{if($('source').value==='polymarket')return;" in js
assert "document.addEventListener('pointerdown',e=>{if(!e.target.closest('.market'))" not in js
print('MOBILE SCROLL SEARCH RETENTION CHECK: passed')

assert 'const gen=polyDetailId;' in js
assert "$('polyBack').onclick=()=>{closePolyPositions();$('results').hidden=!$('results').childElementCount}" in js
assert 'root.hidden=!ordered.length||' in js
print('DISCOVERY MARKET NAVIGATION RETENTION CHECK: passed')

assert "const polySortLabels={volume:'Volume 24h',liquidity:'Liquidity',end:'End Date'}" in js
assert "const sort=s==='ibkr'?'name':'volume'" in js
assert "new Option('Time Remaining','time_remaining')" not in js and "delete d.filters.remaining_hours;delete d.filters.time_remaining" in js
print('END PRIORITY DEFAULT AND LEGACY END UI REMOVAL CHECK: passed')

assert 'payload=discoveryPayload();if(q)payload=JSON.stringify' in js
assert "eventPayload=payload" in js

# Discovery snapshots must preserve exactly the matched outcomes.
from app import merge_discovery_contracts
snap=merge_discovery_contracts([{'market_id':'1','positions':[{'id':'111'}]}],[{'market_id':'1','positions':[{'id':'112'}]}])
assert len(snap)==1 and [p['id'] for p in snap[0]['positions']]==['111','112']
assert 'if(Array.isArray(event.contracts))' in js and 'Search snapshot' in js
print('MATCHED OUTCOME SNAPSHOT CHECK: passed')

assert poly_end_priority({},dict(base,umaResolutionStatus='disputed'),now,1) is None
assert poly_end_priority({},dict(base,umaResolutionStatus='resolved'),now,1) is None
assert poly_end_priority({'ended':True},base,now,1) is None

assert poly_end_priority({},dict(base,umaResolutionStatus='proposed'),now,1) is None
assert poly_end_priority({'live':True},dict(base,endDate='2026-12-20T08:00:00Z'),now,1) is None
assert poly_end_priority({'ended':True},dict(base,endDate='2026-12-10T08:00:00Z'),now,1) is None

assert 'function sortFoundResults(items)' in js and 'resultGroupPriority' not in html

assert {'liquidity','change'} <= set(dated_results[0]['discovery_metrics'])

assert 'function saveSortSettings()' in js and 'id="resultSort"' not in html
assert 'const key=discoveryState.sort,dir=discoveryState.direction' in js

from app import poly_remaining_start
assert poly_remaining_start({'startDate':'2026-12-01'}, {'endDate':'2026-12-20','createdAt':'2026-11-01'}) == ('2026-12-01','event start')
assert poly_remaining_start({}, {'endDate':'2026-12-20','startDate':'2026-12-21','createdAt':'2026-11-01'}) == ('2026-11-01','market creation')
assert poly_remaining_start({}, {'endDate':'2026-12-20'}) == (None,None)
assert 'function remainingTimeLabel(' in js and 'Search order</option>' not in html and 'value="time_remaining"' not in html
print('REMAINING TIME METADATA CHECK: passed')

from app import _SHARED_FIELDS
assert _SHARED_FIELDS.fullmatch('ml4-resultSortPreferences')
assert _SHARED_FIELDS.fullmatch('ml6-c123-profile-v1-polymarket-customPresets')
assert not _SHARED_FIELDS.fullmatch('ml4-password')
assert 'await loadShared();' in js and 'sharedWrite(prefix+k,v)' in js
print('SHARED UI SETTINGS CHECK: passed')

assert 'wss://sports-api.polymarket.com/ws' not in js
assert "if(label==='Live')return sportsProgress" in js
assert 'function connectSports(' not in js
assert 'id="refreshSearch"' in html
assert 'refresh:async()=>{' in js
print('SPORTS MANUAL REFRESH CHECK: passed')

assert 'function compactMoney(' in js and 'function compactEnd(' in js
assert 'el.append(first,second)' in js and 'sports-api.polymarket.com/ws' not in js
print('COMPACT DISCOVERY DISPLAY CHECK: passed')

assert js.count('async function initializeMarketLab()') == 1
assert js.count('function esportsProgress(') == 1
assert 'const esports=esportsProgress(d)' in js
print('ESPORTS FORMAT CHECK: passed')

from app import sports_display_label
assert sports_display_label({'slug':'bun-freiburg-stuttgart'}) == 'Bundesliga'
assert sports_display_label({'tags':[{'label':'Basketball'},{'label':'NBA'}]}) == 'NBA'
assert sports_display_label({'title':'Valorant: A vs B'}) == 'Valorant'
assert 'metrics.sport_label||metrics.category' in js
print('SPORT LABEL AND ELAPSED DISPLAY CHECK: passed')

# Effective End Date is local, independent of Live/Active status and raw API end dates.
from app import poly_effective_end,poly_tradeable
start='2026-12-17T00:00:00Z'
for sport,minutes in [('NBA',150),('NHL',165),('NFL',195),('soccer',120),('tennis BO5',240),('UFC',60),('unknown event',180)]:
    assert poly_effective_end({}, {'gameStartTime':start,'category':sport,'endDate':'2030-01-01T00:00:00Z'})==discovery_time('2030-01-01T00:00:00Z')
assert poly_effective_end({}, {'endDate':start})==discovery_time(start)
assert not poly_tradeable({'acceptingOrders':False,'closed':False})
effective_cfg=discovery_config(json.dumps({'effective_end':True,'api_order':True,'sort':'end','direction':'asc'}),'polymarket')
assert not effective_cfg['api_order']
assert [r['id'] for r in discovery_sort([{'id':'live','sort_value':2,'discovery_metrics':{'notification_status':'Live'}},{'id':'active','sort_value':1}],effective_cfg)]==['active','live']
print('EFFECTIVE END DATE CHECK: passed')

# Optional effective end window, with no mandatory limit.
from app import poly_effective_window
for requested,expected in [(None,None),(3,3),(.25,.25)]:
    cfg=discovery_config(json.dumps({'effective_end':True,'filters':{} if requested is None else {'end':requested}}),'polymarket')
    assert cfg['filters'].get('end')==expected
assert poly_effective_window(86400,0)
assert not poly_effective_window(86401,0)
assert not poly_effective_window(0,0)
assert not poly_effective_window(None,0)
assert poly_effective_window(21600,0,.25)
assert not poly_effective_window(21601,0,.25)
assert poly_effective_window(172800,0,2)
assert not poly_effective_window(172801,0,2)
assert "end:['End Date','number','Within (hours)',1]" in js
print('OPTIONAL EFFECTIVE END WINDOW CHECK: passed')

assert '<option value="end">End Date</option>' in html
assert "cmp(resultMetric(a,key,dir),resultMetric(b,key,dir),dir)" in js
assert "cmp(resultStart(a),resultStart(b),'asc')" not in js
assert 'statusLine' in js
print('RESULT END DATE SORT CHECK: passed')

assert dated_results[0]['discovery_metrics']['game_start_time'] is None

# Effective date filters must use local ranking, even when native order was requested.
assert not discovery_config(json.dumps({'effective_end':True,'api_order':True,'filters':{'end':1},'sort':'volume','direction':'desc'}),'polymarket')['api_order']

assert 'volumes.reduce((a,b)=>a+b,0)' in js
assert 'market_count:contracts.length' in js
assert 'mergeSnapshotContracts(event.contracts)' in js

assert '<option value="volume24h" selected>Volume 24h</option><option value="end">End Date</option></select>' in html

assert "if(!Number.isInteger(metrics.market_count)){first.textContent=[statusLine()," in js
assert 'second.remove()' in js

assert poly_tradeable({'acceptingOrders':True})
assert not poly_tradeable({}) and not poly_tradeable({'acceptingOrders':None})

assert "key==='end'?Number(discoveryIsLive(b.discovery_metrics))-Number(discoveryIsLive(a.discovery_metrics))" in js

assert 'function discoveryScoreParts(d)' in js
assert 'aiStatusPainters.set(first,paintStatus)' in js


assert "add(['● LIVE',discoveryScoreParts(d)].filter(Boolean).join(' · '),'#34d399','700')" in js
assert 'Score unavailable' not in js

assert 'Sports Data' in js and 'websocket:_raw||null' not in js
assert '[d.score,d.period,d.elapsed]' in js

assert 'const state=d.liveState' in js and 'walk(state)' in js


assert 'function aiLiveText(' in js and 'function aiRemainingDate(' in js

assert 'function aiParseLeft(' in js and "key==='end'?(aiSortCompare(a,b)||" in js
assert 'local??entry.percent' in js

assert 'function aiDateLeftLabel(p)' in js
assert 'aiRemainingDate(discoveryEventMetrics(e))' in js

assert html.index('id="searchForm"') < html.index('id="aiToggle"') < html.index('id="refreshSearch"') < html.index('</form>',html.index('id="searchForm"'))

assert 'function aiLiveCard(' in js and 'played_minutes' in js and 'remaining_minutes' in js
assert 'class="search-ai-icon"' not in html

assert 'aiLiveClock(m.game_start_time??d.gameStartTime)' in js and 'live-metrics' in js

assert 'function aiLiveScore(d)' in js and 'live-scoreboard' in js
