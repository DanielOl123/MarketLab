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

assert 'id="drawTool"' in html and 'if(drawingPointer===null&&!document.hidden' in js
assert all('id="'+k+'"' not in html for k in ('refresh','replayToggle','replayPicker','replayControls','freeLayout','resetLayout'))
assert 'function updateDrawingControls()' in js and 'function startReplay' not in js and 'function wireWindow' not in js
print('FIXED LAYOUT AND DRAWING UI CHECK: passed')

assert 'drawingPointer!==null||pointers.size||e.isPrimary===false' in js and 'getCoalescedEvents' in js
assert 'touch-action:none' in (static/'style.css').read_text()
print('MOBILE DRAWING CHECK: passed')

assert "legacyPeriodVariants=new Set(['ema20','ema50','ema200','sma50','sma200'])" in js
assert 'if(!isCatalogPreset(k)||!isAvailable(k)' in js
print('UNIQUE INDICATOR CATALOG CHECK: passed')

from app import flow_trade_summary,flow_book_summary
flow=flow_trade_summary([{'asset':'1','timestamp':100,'size':30,'side':'BUY'},{'asset':'1','timestamp':101,'size':10,'side':'SELL'},{'asset':'2','timestamp':101,'size':999,'side':'BUY'}],'1',90,110)
assert flow['cvd']==20 and flow['cvd_ratio']==.5 and flow['trades']==2
bk=flow_book_summary({'asset_id':'1','market':'abc','timestamp':'100','bids':[{'price':'.4','size':'300'},{'price':'.39','size':'100'}],'asks':[{'price':'.42','size':'100'}]},'1','abc',1,101)
assert abs(bk['obi']-.5)<1e-10 and abs(bk['spread']-.02)<1e-10
try:flow_book_summary({'asset_id':'1','market':'abc','timestamp':'100','bids':[{'price':'.4','size':'300'}],'asks':[{'price':'.42','size':'100'}]},'1','abc',1,1000)
except ValueError:pass
else:raise AssertionError('stale book accepted')
assert 'id="useStrategy"' in html and 'id="testStrategy"' in html
print('ORDER FLOW FORMULA CHECK: passed')

assert 'id="flowObi" type="number" min="0" max="100" step="0.1" value="60"' in html and '<option value="900" selected>15 min</option>' in html
assert 'id="testStrategy" hidden disabled' in html and 'id="recordFlow" hidden disabled' in html
assert all('id="'+k+'"' not in html for k in ('flowSpread','flowDepth','flowTrades','flowDirection'))
print('ORDER FLOW DEFAULTS CHECK: passed')

from app import flow_market_volume,flow_market_page,flow_scan_page,_FLOW_EXPIRY_SECONDS,_FLOW_VOLUME_MIN
from datetime import datetime,timezone
assert _FLOW_EXPIRY_SECONDS==72*3600 and _FLOW_VOLUME_MIN==10000 and flow_market_volume({'volumeNum':1000000}) is None
import app as flow_module
from unittest.mock import patch
anchor=1800000000
def mock_market(i,seconds,volume=None):
    m={'id':str(i),'active':True,'closed':False,'conditionId':'0x'+str(i)*64,'question':str(i),'clobTokenIds':[str(i*2-1),str(i*2)],'outcomes':['Yes','No'],'outcomePrices':['0.5','0.5'],'endDate':datetime.fromtimestamp(anchor+seconds,timezone.utc).isoformat()}
    if volume is not None:m['volume24hr']=volume
    return m
mock_markets=[mock_market(1,1,10000),mock_market(2,72*3600,10001),mock_market(3,72*3600+1,10000000),mock_market(4,0,10000000),mock_market(5,2,9999.99),mock_market(6,3),mock_market(7,4,0)]
with patch.object(flow_module,'get',return_value={'markets':mock_markets,'next_cursor':'next'}) as mocked:
    outcomes,cursor,count,invalid=flow_market_page(anchor=anchor)
    assert len(outcomes)==4 and cursor=='next' and count==2 and invalid==0
    params=mocked.call_args.args[1]
    assert params['order']=='endDate' and params['ascending']=='true'
    assert 'end_date_min' in params and 'end_date_max' in params and 'volume_num_min' not in params
    assert {m['condition'] for m in outcomes}=={'0x'+'1'*64,'0x'+'2'*64}
with patch.object(flow_module,'flow_market_page',return_value=(outcomes[:2],'',1,0)),patch.object(flow_module,'flow_batch_books',return_value=({'1':{'obi':.29},'2':{'obi':-.31}},0)),patch.object(flow_module,'flow_candidate_group',return_value=([],0)) as candidate:
    result=flow_scan_page(901,5,.3,'test-cursor',anchor)
    assert result['checked']==2 and result['obi_filtered']==1 and result['candidates']==1
    assert candidate.call_args.args[0][0]['id']=='2'
assert 'id="flowExpiry"' in html and 'volume-breakout-page' in (static/'strategies.js').read_text()
assert 'id="flowVolume"' in html and 'volume_min:String(p.volumeMin)' in (static/'strategies.js').read_text()
print('72 HOUR AND $10K DAILY VOLUME SCREEN AND OBI FIRST CHECK: passed')

from app import flow_end_date
assert flow_end_date({'endDate':'2026-12-16T12:00:00Z'})[0]<flow_end_date({'endDate':'2026-12-17T12:00:00Z'})[0]
assert flow_end_date({'endDate':'invalid','endDateIso':'2026-12-16'})[1]=='2026-12-16'
assert flow_end_date({})==(None,None)
strategy_js=(static/'strategies.js').read_text()
assert '.sort(endSort)' in strategy_js and 'new AbortController()' in strategy_js and 'controller.signal.aborted' in strategy_js
print('EXPIRY SORT AND STOP SEARCH CHECK: passed')

from app import flow_indicator_snapshot
with patch.object(flow_module,'flow_trade_window',return_value=([{'asset':'123','timestamp':int(__import__('time').time()),'size':10,'side':'BUY'}],'test')),patch.object(flow_module,'get',side_effect=ValueError('book unavailable')):
    snap=flow_indicator_snapshot('123','0x'+'3'*64,900,5)
    assert snap['cvd_ratio']==1 and snap['obi'] is None and 'obi_error' in snap
assert all('id="'+k+'"' in html for k in ('flowIndicatorPanes','flowCvdChart','flowObiChart'))
strategy_js=(static/'strategies.js').read_text()
assert 'activateFlow(p)' in strategy_js and 'seedFlow(row,p)' in strategy_js and 'order-flow-indicators?' in strategy_js
print('STRATEGY INDICATOR PANES CHECK: passed')

from app import FlowWatchRequest,flow_watch_snapshots
from pydantic import ValidationError
try:FlowWatchRequest(targets=[{'id':str(i),'condition':'0x'+'4'*64} for i in range(31)])
except ValidationError:pass
else:raise AssertionError('watch accepts more than thirty targets')
with patch.object(flow_module,'flow_batch_books',return_value=({},1)),patch.object(flow_module,'flow_trade_window',return_value=([{'asset':'456','timestamp':int(__import__('time').time()),'size':10,'side':'BUY'}],'test')):
    watch=flow_watch_snapshots([{'id':'456','condition':'0x'+'4'*64}],900,5)
    assert watch['rows'][0]['cvd_ratio']==1 and watch['rows'][0]['obi'] is None
strategy_js=(static/'strategies.js').read_text()
assert 'MAX_FLOW_RESULTS' not in strategy_js and 'order-flow-watch' not in strategy_js and 'Close result' not in strategy_js and 'closedResults' not in strategy_js
assert all('id="'+k+'"' in html for k in ('flowWatchStatus','hideCvdPane','hideObiPane'))
print('BOUNDED WATCH BATCH CHECK: passed')

assert 'FLOW_REFRESH_MS=5000' in strategy_js and 'await waitScanPage(' in strategy_js and 'scheduleFlow(ms=FLOW_REFRESH_MS)' in strategy_js
assert 'FLOW_REFRESH_MS=5000' in strategy_js and 'await waitScanPage(' in strategy_js
print('FIVE SECOND STRATEGY REFRESH CHECK: passed')

assert 'cursor=data.next_cursor' in strategy_js and 'function appendSnapshots(' in strategy_js
assert 'if(target.has(id)' in strategy_js and 'snapshotRows.delete' not in strategy_js
assert len(FlowWatchRequest(targets=[{'id':str(i),'condition':'0x'+'4'*64} for i in range(30)]).targets)==30
print('UNLIMITED IMMUTABLE RESULTS CHECK: passed')

from app import poly_event_url
assert poly_event_url({'events':[{'slug':'example-event'}]})=='https://polymarket.com/event/example-event'
assert poly_event_url({'slug':'unverified-market-slug'}) is None
assert poly_event_url({}, {'slug':'https://evil.example'}) is None
assert 'id="marketLink"' in html and 'function syncMarketLink()' in js
print('POLYMARKET EVENT LINK CHECK: passed')

assert hasattr(flow_module.polymarket_ranked,'cache_info') and not hasattr(poly_event_url,'cache_info')
print('EVENT LINK CACHE REGRESSION CHECK: passed')

assert 'function snapshotPrice(' in strategy_js and 'strategy-result-price' in strategy_js
assert ' · Match ' not in strategy_js and 'scheduleWatchRefresh' not in strategy_js
import inspect
assert '_flow_watch_cache[key]=(started,result)' in inspect.getsource(flow_watch_snapshots)
print('SNAPSHOT PRICE AND CACHE CHECK: passed')

assert 'value:row.price' in strategy_js and 'value:(row.bid+row.ask)/2' not in strategy_js
assert 'value:row.price' in strategy_js and 'Polymarket outcome price (Gamma snapshot at discovery)' in strategy_js
assert all(m['price']==0.5 for m in outcomes)
print('ORIGINAL POLYMARKET OUTCOME PRICE CHECK: passed')

assert 'function nextQuotePreview(' in js and 'function displayQuoteCandle(' in js
assert 'data=rows;' in js and 'quote_preview:true' in js and 'r.quote_preview?' in js
assert "'quote_bucket':bucket(quote_time,unit,n)" in inspect.getsource(flow_module.poly)
print('LIVE QUOTE PREVIEW CHECK: passed')

# Volume Breakout: complete aligned candles, baseline excludes signal candle.
from app import breakout_metrics,breakout_candidate_group
end=900*100
trades=[]
for i in range(20):
    trades.append({'token_id':'1','timestamp':end-(21-i)*900+10,'price':.40,'size':10,'side':'BUY'})
for i in range(3):
    trades.append({'token_id':'1','timestamp':end-900+10+i,'price':.42,'size':10,'side':'BUY'})
trades.append({'token_id':'1','timestamp':end,'price':.99,'size':10000,'side':'SELL'})
trades.append({'token_id':'2','timestamp':end-10,'price':.99,'size':10000,'side':'SELL'})
metrics=breakout_metrics(trades,'1',end)
assert metrics['rvol']==3 and abs(metrics['price_change']-.02)<1e-10
assert metrics['cvd_deltas']==[10,10,30] and metrics['trades']==3
assert abs(metrics['max_trade_share']-1/3)<1e-10
assert breakout_metrics(trades[20:],'1',end)['rvol'] is None
assert breakout_metrics([], '1',end)['price_change'] is None
with patch.object(flow_module,'flow_market_page',return_value=(outcomes[:2],'',1,0)),patch.object(flow_module,'flow_batch_books',return_value=({'1':{'obi':.2},'2':{'obi':-.31}},0)),patch.object(flow_module,'breakout_candidate_group',return_value=([],0)) as candidate:
    result=flow_scan_page(900,5,.2,'breakout-test-cursor',anchor,breakout=True)
    assert result['candidates']==1 and candidate.call_args.args[0][0]['id']=='1'
assert 'Volume Breakout · Polymarket' in html and 'volume-breakout-page?' in strategy_js
print('VOLUME BREAKOUT METRICS AND BUY-SIDE SCAN CHECK: passed')

# Configurable breakout inputs and non-default calculations.
assert 'Polymarket · Ends within 72 hours' not in html
for field in ('flowExpiry','flowVolume','flowBaseline','flowCvdCandles','flowMinTrades','flowMaxTradeShare'):
    assert 'id="'+field+'"' in html and field in strategy_js
custom=breakout_metrics(trades,'1',end,900,2,2)
assert custom['rvol']==3 and custom['cvd_deltas']==[10,30]
with patch.object(flow_module,'get',return_value={'markets':mock_markets,'next_cursor':'next'}):
    custom_outcomes,_,_,_=flow_market_page(anchor=anchor,expiry_hours=1,volume_min=9999)
    assert {m['id'] for m in custom_outcomes}=={'1','2','9','10'}
