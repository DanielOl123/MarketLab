'use strict';
// Shared preferences are loaded before application initialization.
const sharedKey=/^(?:ml4-|ml6-c[a-z0-9]{1,24}-)(?:automationSearchQuery|currentSource|currentMarket|marketsBySource|watch|resultSortPreferences|profilesMigrated|discovery-end48-migrated|discovery-v[12]-(?:kraken|polymarket|ibkr)|(?:profile-v1-(?:kraken|polymarket|ibkr)-)?(?:customPresets|paneHeights|indicators|lastMigrated|chartType|extraCharts|floatRects|floating|layout|chartViews))$/;
let sharedPending={},sharedTimer,sharedBusy=false;
function localShared(){const out={};try{for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);if(sharedKey.test(k))out[k]=JSON.parse(localStorage.getItem(k))}}catch{}return out}
async function sharedPost(settings,seed=false){const r=await fetch('/api/shared-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({settings,seed}),keepalive:JSON.stringify(settings).length<50000});if(!r.ok)throw Error('Shared settings unavailable')}
async function loadShared(){try{const r=await fetch('/api/shared-settings',{cache:'no-store',signal:AbortSignal.timeout(5000)});if(!r.ok)throw Error();const {settings}=await r.json();if(!Object.keys(settings).length){const local=localShared();if(Object.keys(local).length)await sharedPost(local,true);const next=await fetch('/api/shared-settings',{cache:'no-store'});if(!next.ok)throw Error();Object.assign(settings,(await next.json()).settings)}for(const [k,v] of Object.entries(settings))if(sharedKey.test(k))localStorage.setItem(k,JSON.stringify(v))}catch(e){console.warn('Shared settings unavailable; local cache used',e)}}
function sharedWrite(k,v){if(!sharedKey.test(k))return;sharedPending[k]=v;clearTimeout(sharedTimer);sharedTimer=setTimeout(flushShared,700)}
async function flushShared(){if(sharedBusy||!Object.keys(sharedPending).length)return;sharedBusy=true;const batch=sharedPending;sharedPending={};try{await sharedPost(batch)}catch(e){sharedPending={...batch,...sharedPending};console.warn('Shared settings save failed',e)}finally{sharedBusy=false;if(Object.keys(sharedPending).length)sharedTimer=setTimeout(flushShared,5000)}}
window.addEventListener('pagehide',()=>{if(Object.keys(sharedPending).length)flushShared()});

async function initializeMarketLab(){
await loadShared();
const $=id=>document.getElementById(id), clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
const embedId=new URLSearchParams(location.search).get('chart');
const embedded=!!(embedId&&/^c[a-z0-9]{1,24}$/.test(embedId));
const prefix=embedded?'ml6-'+embedId+'-':'ml4-';
if(embedded)document.body.classList.add('embedded');
const rawStore=(k,v)=>{try{localStorage.setItem(prefix+k,JSON.stringify(v));sharedWrite(prefix+k,v)}catch{}};
const rawRead=(k,d)=>{try{return JSON.parse(localStorage.getItem(prefix+k))??d}catch{return d}};
const sourceNames=['kraken','polymarket','ibkr'];
let profileSource=rawRead('currentSource',rawRead('currentMarket',null)?.source||'kraken');
if(!sourceNames.includes(profileSource))profileSource='kraken';
const profileKeys=new Set(['customPresets','paneHeights','indicators','lastMigrated','chartType','extraCharts','floatRects','floating','layout','chartViews']);
const profileKey=(source,k)=>'profile-v1-'+source+'-'+k;
const store=(k,v)=>rawStore(profileKeys.has(k)?profileKey(profileSource,k):k,v);
const read=(k,d)=>rawRead(profileKeys.has(k)?profileKey(profileSource,k):k,d);
// Migrate the former shared settings only to the source actually open at upgrade.
if(!rawRead('profilesMigrated',false)){
 for(const k of profileKeys){const prior=rawRead(k,null);if(prior!==null&&rawRead(profileKey(profileSource,k),null)===null)rawStore(profileKey(profileSource,k),prior)}
 rawStore('profilesMigrated',true);
}

const canvas=$('chart'), workspace=$('workspace');
const standardIntervals=[[1,'1m'],[2,'2m'],[3,'3m'],[5,'5m'],[10,'10m'],[15,'15m'],[30,'30m'],[45,'45m'],[60,'1h'],[120,'2h'],[180,'3h'],[240,'4h'],['1D','1D'],['1W','1W'],['1M','1M'],['3M','3M'],['6M','6M'],['12M','12M']];
const sourceConfig={
 kraken:{placeholder:'BTC, ETH, SOL…',hint:'',intervals:standardIntervals},
 polymarket:{placeholder:'Search by event name…',hint:'',intervals:standardIntervals},
 ibkr:{placeholder:'AAPL, MSFT, NVDA…',hint:'',intervals:standardIntervals}
};
const presets={
 ema20:{label:'EMA 20',specs:[['ema20','ema(close, 20)']],colors:['#e8c16d']},
 ema50:{label:'EMA 50',specs:[['ema50','ema(close, 50)']],colors:['#79a8ff']},
 sma200:{label:'SMA 200',specs:[['sma200','sma(close, 200)']],colors:['#cb98f8']},
 bollinger:{label:'Bollinger Bands',specs:[['bbmid','sma(close, 20)'],['bbupper','sma(close, 20) + 2 * std(close, 20)'],['bblower','sma(close, 20) - 2 * std(close, 20)']],colors:['#92a7c7','#6387ca','#6387ca']},
 rsi14:{label:'RSI 14',specs:[['rsi14','rsi(close, 14)']],colors:['#b8a0fa'],pane:true},
 macd:{label:'MACD',specs:[['macd','ema(close, 12) - ema(close, 26)'],['signal','ema(macd, 9)']],colors:['#6d9cff','#e8c16d'],pane:true},
 volume:{label:'Volume',specs:[],colors:['#72d0b6'],pane:true,volume:true}
};
Object.assign(presets,{"sma20":{"label":"SMA 20","specs":[["sma20","sma(close, 20)"]],"colors":["#60a5fa"]},"sma50":{"label":"SMA 50","specs":[["sma50","sma(close, 50)"]],"colors":["#fca5a5"]},"ema9":{"label":"EMA 9","specs":[["ema9","ema(close, 9)"]],"colors":["#5eead4"]},"ema200":{"label":"EMA 200","specs":[["ema200","ema(close, 200)"]],"colors":["#f472b6"]},"wma20":{"label":"WMA 20","specs":[["wma20","wma(close, 20)"]],"colors":["#c4b5fd"]},"atr14":{"label":"ATR 14","specs":[["atr14","atr(14)"]],"colors":["#fbbf24"],"pane":true},"stoch":{"label":"Stochastic 14, 3","specs":[["stochk","100 * (close - lowest(low, 14)) / (highest(high, 14) - lowest(low, 14))"],["stochd","sma(stochk, 3)"]],"colors":["#60a5fa","#fbbf24"],"pane":true},"stochrsi":{"label":"Stochastic RSI 14","specs":[["srsi","100 * (rsi(close, 14) - lowest(rsi(close, 14), 14)) / (highest(rsi(close, 14), 14) - lowest(rsi(close, 14), 14))"]],"colors":["#c084fc"],"pane":true},"cci20":{"label":"CCI 20","specs":[["cci20","cci(20)"]],"colors":["#fbbf24"],"pane":true},"roc12":{"label":"ROC 12","specs":[["roc12","roc(close, 12)"]],"colors":["#5eead4"],"pane":true},"momentum":{"label":"Momentum 10","specs":[["mom10","close - lag(close, 10)"]],"colors":["#60a5fa"],"pane":true},"williams":{"label":"Williams %R 14","specs":[["willr","-100 * (highest(high, 14) - close) / (highest(high, 14) - lowest(low, 14))"]],"colors":["#a78bfa"],"pane":true},"donchian":{"label":"Donchian Channel 20","specs":[["donhi","highest(high, 20)"],["donlo","lowest(low, 20)"],["donmid","(donhi + donlo) / 2"]],"colors":["#60a5fa","#60a5fa","#9ca3af"]},"keltner":{"label":"Keltner Channel 20","specs":[["kcmid","ema(close, 20)"],["kchi","kcmid + 2 * atr(10)"],["kclo","kcmid - 2 * atr(10)"]],"colors":["#fbbf24","#f59e0b","#f59e0b"]},"adx14":{"label":"ADX 14","specs":[["adx14","adx(14)"]],"colors":["#fb923c"],"pane":true},"obv":{"label":"On-Balance Volume","specs":[["obv_line","obv()"]],"colors":["#34d399"],"pane":true,"requiresVolume":true},"mfi14":{"label":"Money Flow Index 14","specs":[["mfi14","mfi(14)"]],"colors":["#c084fc"],"pane":true,"requiresVolume":true},"vwma20":{"label":"VWMA 20","specs":[["vwma20","sma(close * volume, 20) / sma(volume, 20)"]],"colors":["#fbbf24"],"requiresVolume":true},"vwap":{"label":"VWAP (UTC day)","specs":[["vwap_day","vwap()"]],"colors":["#f472b6"],"requiresVolume":true},"awesome":{"label":"Awesome Oscillator","specs":[["ao","sma((high + low) / 2, 5) - sma((high + low) / 2, 34)"]],"colors":["#34d399"],"pane":true},"std20":{"label":"Standard Deviation 20","specs":[["std20","std(close, 20)"]],"colors":["#93c5fd"],"pane":true}});
Object.assign(presets,{turnover:{label:'Trading turnover',specs:[['turnover_line','turnover']],colors:['#55b6da'],pane:true,requiresVolume:true},cvd:{label:'Cumulative Volume Delta',specs:[['cvd_line','cvd()']],colors:['#42c4a0'],pane:true,requiresVolume:true}});
const legacyPeriodVariants=new Set(['ema20','ema50','ema200','sma50','sma200']);
function isCatalogPreset(k){return !legacyPeriodVariants.has(k)}
const originalPresets=JSON.parse(JSON.stringify(presets));
let savedPresets={};
function restoreDefinitions(){
 for(const k of Object.keys(presets))delete presets[k];
 Object.assign(presets,JSON.parse(JSON.stringify(originalPresets)));
 savedPresets=read('customPresets',{});
 if(!savedPresets||typeof savedPresets!=='object'||Array.isArray(savedPresets))savedPresets={};
 for(const [k,p] of Object.entries(savedPresets)){if((Object.hasOwn(originalPresets,k)||/^custom_[a-z0-9]{1,24}$/.test(k))&&p&&typeof p.label==='string'&&Array.isArray(p.specs)&&p.specs.every(x=>Array.isArray(x)&&x.length===2&&typeof x[0]==='string'&&typeof x[1]==='string')&&Array.isArray(p.colors))presets[k]=p}
}
for(const s of sourceNames){
 const key=profileKey(s,'indicators'),old=rawRead(key,null);if(Array.isArray(old)&&old.includes('last'))rawStore(key,old.filter(k=>k!=='last'));
 const defsKey=profileKey(s,'customPresets'),defs=rawRead(defsKey,null);if(defs&&Object.hasOwn(defs,'last')){delete defs.last;rawStore(defsKey,defs)}
}
restoreDefinitions();
const paneViews=new Map(),paneMetrics=new Map(),paneCursors=new Map();
const probability=()=>kind==='observations'||kind==='poly_ohlc'||kind==='poly_ohlcv';
const hasVolume=()=>['ohlcv','poly_ohlcv'].includes(kind)&&rows.some(r=>Number.isFinite(r.volume)&&r.volume>0)&&rows.every(r=>Number.isFinite(r.volume)&&r.volume_complete!==false);
function readPaneHeights(){const h=read('paneHeights',{});return h&&typeof h==='object'&&!Array.isArray(h)?h:{}}
let paneHeights=readPaneHeights();
function paneHeight(k){return clamp(Number(paneHeights[k])||145,80,480)}
function resizePane(c,k,height,save=true){paneHeights[k]=clamp(height,80,480);c.style.height=paneHeights[k]+'px';if(save)store('paneHeights',paneHeights);redraw()}
function scalePane(k,f){const v=paneViews.get(k);if(!v)return;v.span=clamp(v.span*f,1e-10,Math.max(1,Math.abs(v.center),v.span)*1e6);v.autoY=false;redraw()}

let quote=null,quotePreview=null,liveQuoteStamp=0,quoteGeneration=0,quoteTimer=null,quoteSocket=null,quoteHeartbeat=null,quoteDisplay=null,quoteCurrency='',partialLast=false,loading=false,searchTimer=null,marketTimer=null,editKey=null;
let barSeconds=60,volumeUnit='',turnoverUnit='',livePriceUnit='';
let dataUpdatedAt=0,indicatorUpdatedAt=0,indicatorError='',refreshRunning=false;
let rows=[],kind='ohlcv',selected=null,view={right:0,count:120,autoY:true,center:0,span:1},metrics=null,crosshair=null;
let availableIndicators=new Set(),availabilityReady=false;
let loadId=0,searchId=0,indId=0,values={},watch=read('watch',[]),active=read('indicators',[]);
if(!Array.isArray(watch))watch=[];watch=watch.filter(v=>v&&sourceConfig[v.source]&&typeof v.id==='string'&&typeof v.label==='string');
function restoreActive(){active=read('indicators',[]);if(!Array.isArray(active))active=[];active=[...new Set(active.filter(k=>Object.hasOwn(presets,k)))];store('indicators',active)}
restoreActive();
let chartViews=read('chartViews',{}),viewContext=null,lastViewJSON='';
if(!chartViews||typeof chartViews!=='object'||Array.isArray(chartViews))chartViews={};
function chartViewKey(m,interval){return JSON.stringify([m.id,String(interval)])}
function manualY(v){return v&&v.autoY===false&&Number.isFinite(v.center)&&Number.isFinite(v.span)&&v.span>0?{autoY:false,center:v.center,span:v.span}:{autoY:true}}
function saveChartView(){
 if(!viewContext||viewContext.source!==profileSource||!rows.length)return;
 const atLatest=view.right>=rows.length-.5;
 const i=clamp(Math.ceil(view.right)-1,0,rows.length-1);
 const snapshot={count:view.count,latest:atLatest,anchor:atLatest?null:rows[i].time,y:manualY(view),panes:Object.fromEntries([...paneViews].filter(([k,v])=>v.autoY===false&&Object.hasOwn(presets,k)).map(([k,v])=>[k,manualY(v)]))};
 const json=JSON.stringify(snapshot);if(json===lastViewJSON)return;lastViewJSON=json;
 delete chartViews[viewContext.key];chartViews[viewContext.key]=snapshot;
 for(const k of Object.keys(chartViews).slice(0,Math.max(0,Object.keys(chartViews).length-100)))delete chartViews[k];
 store('chartViews',chartViews);
}
function restoreChartView(m,interval){
 viewContext={source:m.source,key:chartViewKey(m,interval)};lastViewJSON='';
 const s=chartViews[viewContext.key];
 if(!s||!rows.length)return;
 if(Number.isFinite(s.count)&&s.count>0)view.count=clamp(s.count,Math.min(5,rows.length),rows.length);
 if(s.latest===false&&Number.isFinite(s.anchor)){const i=rows.findIndex(r=>r.time>=s.anchor);view.right=clamp(i<0?rows.length:i+1,view.count,rows.length)}else view.right=rows.length;
 const y=manualY(s.y);if(!y.autoY)Object.assign(view,y);
 paneViews.clear();for(const [k,v] of Object.entries(s.panes||{})){const y=manualY(v);if(!y.autoY&&Object.hasOwn(presets,k))paneViews.set(k,y)}
}
function switchProfile(s){
 if(s===profileSource)return;
 saveChartView();viewContext=null;lastViewJSON='';closeEditor();profileSource=s;
 restoreDefinitions();restoreActive();paneHeights=readPaneHeights();
 chartViews=read('chartViews',{});if(!chartViews||typeof chartViews!=='object'||Array.isArray(chartViews))chartViews={};
 paneViews.clear();paneCursors.clear();paneMetrics.clear();availableIndicators=new Set();availabilityReady=false;
 const type=read('chartType','candle');$('chartType').value=[...$('chartType').options].some(o=>o.value===type)?type:'candle';
 $('indicatorSearch').value='';restoreSourceLayout();
}

function status(message='',error=false){$('status').textContent=message;$('status').classList.toggle('error',error)}
async function api(url,body,signal){const r=await fetch(url,body===undefined?{signal}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});const raw=await r.text();let j;try{j=JSON.parse(raw)}catch{throw Error('Server response '+r.status)}if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'Request failed ('+r.status+')');return j}
function setLive(message,stale=false){const price=$('price');price.title=message;price.classList.toggle('quote-stale',stale)}
function intervalText(v){return /^\d+$/.test(v)?(+v%60===0?(+v/60)+'h':v+'m'):v}
function customInterval(value){const v=value.trim();if(/^\d+$/.test(v)&&+v>=1&&+v<=1440)return String(+v);const match=/^(\d+)([DWM])$/.exec(v.toUpperCase());if(match&&+match[1]>=1&&+match[1]<={D:365,W:52,M:12}[match[2]])return +match[1]+match[2];return null}
function formatEndDate(value){if(typeof value!=='string')return 'Unavailable';const d=new Date(value);if(!Number.isFinite(d.getTime()))return 'Unavailable';if(/^\d{4}-\d{2}-\d{2}$/.test(value)){const [y,m,day]=value.split('-');return day+'.'+m+'.'+y}const pad=n=>String(n).padStart(2,'0');return pad(d.getDate())+'.'+pad(d.getMonth()+1)+'.'+d.getFullYear()+' '+pad(d.getHours())+':'+pad(d.getMinutes())}
function refreshLabel(){const m=selected;if(!m){$('info').textContent='';return}const tf=$('interval').selectedOptions[0]?.text||intervalText($('interval').value);let text='Timeframe: '+tf;if(m.source==='polymarket'){text+=' · End: '+formatEndDate(m.end_date)} $('info').textContent=text}
function setupSource(s,keep){closePolyPositions();loadDiscoverySettings(s);const c=sourceConfig[s];$('source').value=s;$('queryLabel').textContent=s==='polymarket'?'Find an event':'Find a market';$('query').placeholder=c.placeholder;$('marketHint').textContent=c.hint;$('marketHint').hidden=!c.hint;const opts=c.intervals.map(([v,l])=>new Option(l,String(v)));if(keep&&customInterval(String(keep))&&!opts.some(o=>o.value===String(keep)))opts.push(new Option(intervalText(String(keep)),String(keep)));opts.push(new Option('+ Custom…','custom'));$('interval').replaceChildren(...opts);$('interval').value=keep&&opts.some(o=>o.value===String(keep))?String(keep):'60';$('interval').dataset.last=$('interval').value;renderTimeframes();$('results').hidden=true;$('results').replaceChildren()}
function validMarket(m,s){return !!(m&&Object.hasOwn(sourceConfig,s)&&m.source===s&&typeof m.id==='string'&&m.id.length&&typeof m.label==='string'&&m.label.length)}
let marketMemory=read('marketsBySource',{});
if(!marketMemory||typeof marketMemory!=='object'||Array.isArray(marketMemory))marketMemory={};
// External event link follows the exact selected Polymarket outcome.
let marketLinkGeneration=0,marketLinkKey='',marketLinkPending=false,marketMetadataCheckedAt=0;
function validPolyLink(url){return typeof url==='string'&&/^https:\/\/polymarket\.com\/event\/[A-Za-z0-9][A-Za-z0-9_-]{0,299}$/.test(url)}
function setMarketLink(url){const link=$('marketLink');const valid=validPolyLink(url);link.hidden=!valid;if(valid)link.href=url;else link.removeAttribute('href')}
async function syncMarketLink(){
 const m=selected,key=m?.source==='polymarket'?String(m.id):'';
 if(key!==marketLinkKey){marketLinkKey=key;++marketLinkGeneration;marketLinkPending=false;marketMetadataCheckedAt=0;setMarketLink(null)}
 if(!key)return;
 if(validPolyLink(m.market_url))setMarketLink(m.market_url);
 if(validPolyLink(m.market_url)&&m.end_date)return;
 if(marketLinkPending||(marketMetadataCheckedAt&&Date.now()-marketMetadataCheckedAt<300000))return;
 marketMetadataCheckedAt=Date.now();
 marketLinkPending=true;const gen=marketLinkGeneration;
 try{
   const data=await api('/api/polymarket/market-link?token='+encodeURIComponent(key));
   if(gen!==marketLinkGeneration||selected?.source!=='polymarket'||String(selected.id)!==key)return;
   if(validPolyLink(data.market_url)){selected.market_url=data.market_url;setMarketLink(data.market_url)}
   if(typeof data.end_date==='string')selected.end_date=data.end_date;
   rememberMarket(selected,$('interval').value);refreshLabel();
 }catch{}finally{if(gen===marketLinkGeneration)marketLinkPending=false}
}
window.addEventListener('marketlab:market',()=>void syncMarketLink());

function rememberMarket(m,interval){if(!m||!validMarket(m,m.source))return;const saved={source:m.source,id:m.id,label:m.label,condition:m.condition||'',market_url:validPolyLink(m.market_url)?m.market_url:null,end_date:m.end_date||null,interval:String(interval||'60')};marketMemory[m.source]=saved;store('marketsBySource',marketMemory);store('currentMarket',saved);store('currentSource',m.source);window.dispatchEvent(new Event('marketlab:market'))}
// Existing workspaces: retain the one previously saved instrument.
const legacyMarket=read('currentMarket',null);
if(legacyMarket&&validMarket(legacyMarket,legacyMarket.source)&&!validMarket(marketMemory[legacyMarket.source],legacyMarket.source)){marketMemory[legacyMarket.source]=legacyMarket;store('marketsBySource',marketMemory)}
async function chooseDefault(s){const request=++searchId;status('Finding highest 24h volume…');try{const m=await api('/api/'+s+'/top');if(request!==searchId||$('source').value!==s||selected)return;if(!m?.id||!m?.label)throw Error('No ranked market returned');selected={source:s,id:String(m.id),label:String(m.label),condition:String(m.condition||''),market_url:m.market_url,end_date:m.end_date};rememberMarket(selected,$('interval').value);$('query').value=s==='polymarket'?'':selected.label;loadMarket(true)}catch(err){if(request===searchId){status('Default market unavailable — search manually.',true);setLive('Select a market',true)}}}
function openSource(s){stopQuotePolling();saveChartView();viewContext=null;switchProfile(s);clearTimeout(searchTimer);++searchId;++loadId;++indId;loading=false;refreshRunning=false;dataUpdatedAt=0;indicatorUpdatedAt=0;indicatorError='';quote=null;quotePreview=null;selected=null;window.dispatchEvent(new Event('marketlab:market'));rows=[];values={};crosshair=null;paneViews.clear();paneCursors.clear();kind=s==='polymarket'?'observations':'ohlcv';clearAvailability();const saved=validMarket(marketMemory[s],s)?marketMemory[s]:null;setupSource(s,saved?.interval);store('currentSource',s);$('query').value=s==='polymarket'?'':saved?.label||'';$('marketName').textContent=saved?.label||'Select a market';$('price').textContent='—';$('info').textContent='';$('empty').textContent='Select a market to start.';$('chartType').disabled=false;status();setLive('Select a market',true);refreshLabel();renderIndicators();draw();if(saved){selected={...saved};rememberMarket(selected,$('interval').value);loadMarket(true)}else{store('currentMarket',null);if(s!=='ibkr')chooseDefault(s)}}
$('source').onchange=()=>openSource($('source').value);
async function searchMarkets(explicit=false){const input=$('query').value.trim(),s=$('source').value,q=s!=='polymarket'&&explicit&&input===selected?.label?'':input,gen=++searchId;stopDiscoveryUI();closePolyPositions();if(s==='polymarket')return searchPolyDiscovery(q,gen);const popular=!q;if(!popular&&s==='polymarket'&&q.length<2){$('results').hidden=true;status();return}if(s==='ibkr'&&popular){status('Enter a symbol to search Interactive Brokers.');return}status(popular?'Loading top markets…':'Searching…');$('results').hidden=true;try{const list=await api(s==='kraken'&&(explicit||discoveryConfigured())?'/api/kraken/discover?'+new URLSearchParams({q,filters:discoveryPayload()}):'/api/'+s+(popular?'/popular':'/search?q='+encodeURIComponent(q)));if(gen!==searchId)return;const results=$('results');results.replaceChildren();if(!Array.isArray(list)||!list.length){status('No matching markets found.');return}if(popular&&!explicit&&!discoveryConfigured()){const title=document.createElement('div');title.className='result-heading';title.textContent=s==='kraken'?'Top USDC pairs · 24h volume':'Top markets · 24h volume';results.append(title)}for(const item of (s==='ibkr'?list.slice().sort((a,b)=>discoveryState.direction==='asc'?String(a.label).localeCompare(String(b.label)):String(b.label).localeCompare(String(a.label))):list)){const id=String(item.id??item.token??'');if(!id)continue;const b=document.createElement('button');b.type='button';const line=document.createElement('span');line.className='result-line';const name=document.createElement('span');name.className='result-name';name.textContent=item.label;const price=document.createElement('span');price.className='result-price';price.textContent=Number.isFinite(item.price)?(s==='polymarket'?(item.price*100).toLocaleString('en-US',{maximumFractionDigits:2})+'%':formatMarketPrice(item.price,s)+(s==='kraken'?' USDC':item.quote_unit?' '+item.quote_unit:'')):'—';price.title=item.price_type||'Price unavailable';line.append(name,price);b.append(line);if((popular||s==='kraken')&&Number.isFinite(item.volume24h)){const small=document.createElement('small');small.textContent='24h volume: '+(s==='polymarket'?Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:2}).format(item.volume24h):formatMarketNumber(item.volume24h,s,{maximumFractionDigits:2,minimumFractionDigits:2}))+' '+(item.volume_unit||'USD');b.append(small)}else if(item.detail){const small=document.createElement('small');small.textContent=item.detail;b.append(small)}b.onclick=()=>{clearTimeout(searchTimer);++searchId;selected={source:s,id,label:String(item.label),condition:String(item.condition||''),market_url:item.market_url,end_date:item.end_date};rememberMarket(selected,$('interval').value);$('query').value=selected.label;$('query').blur();results.hidden=true;loadMarket(true)};results.append(b)}results.hidden=false;status('')}catch(err){if(gen===searchId)status(err.message,true)}}

const discoveryDefs={
 polymarket:{category:['Category','category',['All','Sports','Politics','Crypto','Economics','Technology','Science','Entertainment'],'Sports'],volume:['Volume 24h','number','Minimum ($)',10000],liquidity:['Liquidity','number','Minimum ($)',5000],end:['End Date','number','Within (hours)',1],price:['Price','range','Outcome price (%)',[10,90]],spread:['Spread','number','Maximum (¢)',2]},
 kraken:{category:['Category','category',['All','USDC','USD','EUR','Other'],'USDC'],volume:['Volume 24h','number','Minimum (USDC)',10000],price:['Price','range','Price (USDC)',[0,100000]],spread:['Spread','number','Maximum (%)',1]},
 ibkr:{}
};
const polySortLabels={volume:'Volume 24h',liquidity:'Liquidity',end:'End Date'};
// Keep previously verified native Volume/Liquidity visible when a build sample has tied values; runtime API ordering checks still apply.
const verifiedPolySorts=['volume','liquidity','end'];
const verifiedPolyCombos=verifiedPolySorts.map(k=>[k]);
function allowedPolyOrder(keys){return verifiedPolyCombos.some(c=>c.length===keys.length&&c.every((k,i)=>k===keys[i]))}
const discoverySorts={polymarket:Object.fromEntries(Object.entries(polySortLabels).filter(([k])=>verifiedPolySorts.includes(k))),kraken:{volume:'Volume 24h',price:'Price',spread:'Spread',name:'Name'},ibkr:{name:'Name'}};
let discoverySource='kraken',discoveryState={filters:{},sort:'volume',direction:'desc'},discoveryRunning=false,discoveryController=null;
function defaultDiscovery(s){const sort=s==='ibkr'?'name':'volume';const direction='desc';return {filters:{},sort,direction,sorts:[{key:sort,direction}]}}
function syncDiscoverySort(){const first=discoveryState.sorts[0];if(first.key==='time_remaining')first.direction='asc';discoveryState.sort=first.key;discoveryState.direction=first.direction;if(discoverySource==='polymarket')for(const rule of discoveryState.sorts)rule.direction=first.direction}
function normalizeDiscoverySorts(saved,s){const available=discoverySorts[s],seen=new Set(),rules=[];const input=Array.isArray(saved?.sorts)?saved.sorts:[{key:saved?.sort,direction:saved?.direction}];for(const rule of input){if(!rule||!Object.hasOwn(available,rule.key)||seen.has(rule.key)||!['asc','desc'].includes(rule.direction))continue;rules.push({key:rule.key,direction:rule.direction});seen.add(rule.key)}if(s==='polymarket'){while(rules.length&&!allowedPolyOrder(rules.map(r=>r.key)))rules.pop()}return rules.length?rules:defaultDiscovery(s).sorts}
function loadDiscoverySettings(s){discoverySource=s;const current=rawRead('discovery-v2-'+s,null),saved=current||rawRead('discovery-v1-'+s,null),d=defaultDiscovery(s);if(saved&&typeof saved==='object'){if(current)d.filters={};for(const k of Object.keys(discoveryDefs[s]))if(Object.hasOwn(saved.filters||{},k))d.filters[k]=saved.filters[k];if(s==='polymarket'&&Object.hasOwn(saved.filters||{},'time_remaining')){if(!Object.hasOwn(d.filters,'remaining_hours'))d.filters.remaining_hours=24;if(rawRead('discovery-hours-primary-migrated',false)||Number(saved.filters.time_remaining)!==10)d.filters.time_remaining=saved.filters.time_remaining;}d.sorts=normalizeDiscoverySorts(saved,s)}if(s==='polymarket'&&!rawRead('discovery-time-remaining-migrated',false)){if(d.filters.end===2||d.filters.end==='2')delete d.filters.end;if(!Object.hasOwn(d.filters,'remaining_hours'))d.filters.remaining_hours=24;rawStore('discovery-time-remaining-migrated',true)}if(s==='polymarket'&&!rawRead('discovery-end48-migrated',false)){if(d.filters.end===3||d.filters.end==='3')d.filters.end=2;rawStore('discovery-end48-migrated',true)}if(s==='polymarket')rawStore('discovery-hours-primary-migrated',true);if(s==='polymarket'){delete d.filters.remaining_hours;delete d.filters.time_remaining;}discoveryState=d;syncDiscoverySort();rawStore('discovery-v2-'+s,d);stopDiscoveryUI();$('filtersPanel').hidden=true;$('sortPanel').hidden=true;$('filtersToggle').setAttribute('aria-expanded','false');$('sortToggle').setAttribute('aria-expanded','false');renderDiscoverySettings()}
function discoveryConfigured(){const d=defaultDiscovery(discoverySource);return Object.keys(discoveryState.filters).length>0||discoveryState.sort!==d.sort||discoveryState.direction!==d.direction||discoveryState.sorts.length>1}
function saveDiscoverySettings(){syncDiscoverySort();rawStore('discovery-v2-'+discoverySource,discoveryState);clearTimeout(searchTimer);++searchId;stopDiscoveryUI();$('results').hidden=true;closePolyPositions();status('');updateDiscoveryButtons();window.marketlabAutomation?.update()}
function discoveryPayload(){const filters={};for(const [k,v] of Object.entries(discoveryState.filters)){if(discoverySource==='polymarket'&&['remaining_hours','time_remaining'].includes(k))continue;if(k==='category'){filters[k]=v;continue}const values=Array.isArray(v)?v:[v];if(values.some(n=>n===''||!Number.isFinite(Number(n))||Number(n)<0))throw Error('Enter valid filter values');filters[k]=Array.isArray(v)?v.map(Number):Number(v);if(k==='price'&&(filters[k][0]>filters[k][1]||(discoverySource==='polymarket'&&filters[k][1]>100)))throw Error('Invalid price range');if((k==='end'||k==='remaining_hours')&&filters[k]===0)throw Error('Enter a positive number of hours');if(k==='time_remaining'&&filters[k]>100)throw Error('Time Remaining must be between 0 and 100%')}return JSON.stringify({...discoveryState,filters,effective_end:discoverySource==='polymarket',api_order:discoverySource==='polymarket'&&discoveryState.sort!=='time_remaining'&&!(discoveryState.sorts||[]).some(r=>r.key==='end')})}
function updateDiscoveryButtons(){const count=Object.keys(discoveryState.filters).filter(k=>k!=='time_remaining').length;$('filtersToggle').textContent='Filters'+(count?' ('+count+')':'');$('filtersToggle').hidden=!Object.keys(discoveryDefs[discoverySource]).length;$('sortToggle').textContent='Sort: '+discoverySorts[discoverySource][discoveryState.sort]+(discoveryState.direction==='asc'?' ↑':' ↓')+(discoveryState.sorts.length>1?' +'+(discoveryState.sorts.length-1):'')}
function renderDiscoverySettings(){
 const defs=discoveryDefs[discoverySource],choices=$('filterChoices'),fields=$('filterFields');choices.replaceChildren();fields.replaceChildren();
 for(const [k,def] of Object.entries(defs)){
  const [label,type,description,initial]=def,active=Object.hasOwn(discoveryState.filters,k),b=document.createElement('button');b.type='button';b.textContent=(active?'✓ ':'+ ')+label;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));b.onclick=()=>{if(active){delete discoveryState.filters[k];if(k==='remaining_hours')delete discoveryState.filters.time_remaining;}else discoveryState.filters[k]=Array.isArray(initial)?[...initial]:initial;saveDiscoverySettings();renderDiscoverySettings()};choices.append(b);if(discoverySource==='polymarket'&&k==='remaining_hours'){b.disabled=true;b.textContent=label;continue}if(!active)continue;
  const field=document.createElement('div');field.className='filter-field';const head=document.createElement('div');head.className='filter-field-head';const name=document.createElement('strong');name.textContent=label;const remove=document.createElement('button');remove.type='button';remove.textContent='×';remove.setAttribute('aria-label','Remove '+label);remove.onclick=b.onclick;head.append(name,remove);field.append(head);
  const numberInput=(caption,value,change)=>{const l=document.createElement('label');l.textContent=caption;const input=document.createElement('input');input.type='number';input.min='0';input.step='any';input.value=String(value);input.oninput=()=>{change(input.value);saveDiscoverySettings()};l.append(input);return l};
  if(type==='category'){const select=document.createElement('select');for(const opt of description)select.add(new Option(opt,opt));select.value=discoveryState.filters[k];select.setAttribute('aria-label',label);select.onchange=()=>{discoveryState.filters[k]=select.value;saveDiscoverySettings()};field.append(select)}
  else if(type==='range'){const range=document.createElement('div');range.className='filter-range';for(const [i,title] of ['Min','Max'].entries())range.append(numberInput(title+' · '+description,discoveryState.filters[k][i],v=>{discoveryState.filters[k][i]=v}));field.append(range)}
  else if(k==='remaining_hours'){field.append(numberInput(description,discoveryState.filters[k],v=>{discoveryState.filters[k]=v}));const input=numberInput('Maximum (%) — optional',discoveryState.filters.time_remaining??'',v=>{if(v==='')delete discoveryState.filters.time_remaining;else discoveryState.filters.time_remaining=v});input.querySelector('input').max='100';field.append(input)}
   else if(k==='end'){const days=discoveryState.filters[k];field.append(numberInput(description,days===''?'':Number((Number(days)*24).toFixed(8)),v=>{discoveryState.filters[k]=v===''?'':Number(v)/24}))}
  else field.append(numberInput(description,discoveryState.filters[k],v=>{discoveryState.filters[k]=v}));fields.append(field);
 }
 $('filterFields').hidden=!Object.keys(discoveryState.filters).length;renderSortSettings();updateDiscoveryButtons();
}
for(const [button,panel] of [['filtersToggle','filtersPanel'],['sortToggle','sortPanel']])$(button).onclick=()=>{$(panel).hidden=!$(panel).hidden;$(button).setAttribute('aria-expanded',String(!$(panel).hidden))};
function renderSortSettings(){
 const root=$('sortRows'),rules=discoveryState.sorts,available=discoverySorts[discoverySource],apiOnly=discoverySource==='polymarket';root.replaceChildren();$('apiSortDirection').hidden=!apiOnly;$('apiDirection').value=discoveryState.direction;$('apiDirection').disabled=discoveryState.sort==='time_remaining';
 const changed=()=>{saveDiscoverySettings();renderSortSettings()};
 const keys=rules.map(r=>r.key),allows=ks=>!apiOnly||allowedPolyOrder(ks),extensions=Object.keys(available).filter(k=>!keys.includes(k)&&allows([...keys,k]));
 for(const [i,rule] of rules.entries()){
  const row=document.createElement('div');row.className='sort-row'+(apiOnly?' api-sort-row':'');
  const criterion=document.createElement('label');criterion.textContent=i===0?'1. Sort by':(i+1)+'. Then by';
  const key=document.createElement('select');for(const [k,label] of Object.entries(available))if(k===rule.key||(!keys.includes(k)&&allows(keys.map((v,n)=>n===i?k:v))))key.add(new Option(label,k));key.value=rule.key;key.onchange=()=>{rule.key=key.value;changed()};criterion.append(key);
  const direction=document.createElement('label');direction.textContent='Direction';const dir=document.createElement('select');dir.add(new Option('Ascending ↑','asc'));dir.add(new Option('Descending ↓','desc'));dir.value=rule.direction;dir.disabled=rule.key==='time_remaining';dir.onchange=()=>{rule.direction=dir.value;changed()};direction.append(dir);
  const actions=document.createElement('div');actions.className='sort-row-actions';
  const button=(label,tip,disabled,fn)=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.title=tip;b.setAttribute('aria-label',tip);b.disabled=disabled;b.onclick=fn;actions.append(b)};
  const moveKeys=d=>{const next=[...keys];[next[i],next[i+d]]=[next[i+d],next[i]];return next};const move=d=>{if(!allows(moveKeys(d)))return;[rules[i],rules[i+d]]=[rules[i+d],rules[i]];changed()};
  if(!apiOnly||rules.length>1){button('↑','Higher priority',i===0||!allows(moveKeys(-1)),()=>move(-1));button('↓','Lower priority',i===rules.length-1||!allows(moveKeys(1)),()=>move(1));button('×','Remove criterion',rules.length===1||!allows(keys.filter((_,n)=>n!==i)),()=>{rules.splice(i,1);changed()})}
  row.append(criterion);if(!apiOnly)row.append(direction);row.append(actions);root.append(row)
 }
 $('addSort').disabled=!extensions.length;$('addSort').hidden=apiOnly&&!extensions.length;
}
$('apiDirection').onchange=()=>{for(const r of discoveryState.sorts)r.direction=$('apiDirection').value;saveDiscoverySettings();renderSortSettings()};
$('addSort').onclick=()=>{const rules=discoveryState.sorts;const key=Object.keys(discoverySorts[discoverySource]).find(k=>!rules.some(r=>r.key===k)&&(discoverySource!=='polymarket'||allowedPolyOrder([...rules.map(r=>r.key),k])));if(!key)return;rules.push({key,direction:discoverySource==='polymarket'?discoveryState.direction:key==='end'||key==='spread'||key==='name'?'asc':'desc'});saveDiscoverySettings();renderSortSettings()};
$('resetFilters').onclick=()=>{discoveryState.filters={};saveDiscoverySettings();renderDiscoverySettings()};
$('resetSort').onclick=()=>{discoveryState.sorts=defaultDiscovery(discoverySource).sorts;saveDiscoverySettings();renderSortSettings()};
$('discoverSearch').onclick=()=>{if(discoveryRunning){cancelDiscovery();return}clearTimeout(searchTimer);$('query').blur();$('filtersPanel').hidden=true;$('sortPanel').hidden=true;$('filtersToggle').setAttribute('aria-expanded','false');$('sortToggle').setAttribute('aria-expanded','false');searchMarkets(true)};
function setDiscoveryRunning(running){discoveryRunning=running;const b=$('discoverSearch');b.textContent=running?'Stop':'Search';b.classList.toggle('search-running',running);b.setAttribute('aria-label',running?'Stop search':'Search markets')}
function stopDiscoveryUI(){if(discoveryController){discoveryController.abort();discoveryController=null}setDiscoveryRunning(false)}
function cancelDiscovery(){window.marketlabAutomation?.stopManual();clearTimeout(searchTimer);++searchId;stopDiscoveryUI();const job=activeKaggleJob;activeKaggleJob=null;if(job){api('/api/kaggle-search/stop',{id:job}).catch(()=>status('Search stopped locally · remote cancellation not confirmed',true));status('Search stopped')}else status('Search stopped · partial results')}
function compareDiscovery(a,b,config){const rules=config.sorts||[{key:config.sort,direction:config.direction}];for(let i=0;i<rules.length;i++){const x=a.sort_values?.[i]??(i===0?a.sort_value:null),y=b.sort_values?.[i]??(i===0?b.sort_value:null);if(x==null&&y==null)continue;if(x==null)return 1;if(y==null)return -1;const cmp=typeof x==='string'?(x<y?-1:x>y?1:0):x-y;if(cmp)return (rules[i].direction==='asc'?1:-1)*cmp}return 0}
function discoveryEventKey(event){return event.group_key||event.event_id}
function mergeSnapshotContracts(...groups){const merged=new Map();for(const group of groups)for(const c of group||[]){const old=merged.get(c.market_id);const positions=new Map((old?.positions||[]).map(p=>[p.id,p]));for(const p of c.positions)positions.set(p.id,p);merged.set(c.market_id,{...c,positions:[...positions.values()]})}return [...merged.values()]}
function mergeDiscoveryEvent(old,item,config){if(!old||!Array.isArray(item.matched_position_ids)||!Array.isArray(old.matched_position_ids))return item;const representative=config.api_order?old:compareDiscovery(old,item,config)<=0?old:item;const ids=[...new Set([...old.matched_position_ids,...item.matched_position_ids])];return {...representative,matched_position_ids:ids,match_count:ids.length,contracts:mergeSnapshotContracts(old.contracts,item.contracts)}}
function sortDiscovery(items,config){return items.slice().sort((a,b)=>compareDiscovery(a,b,config))}
const sportsUpdates=new Map(),sportsNodes=new Map();
let sportsSocket=null,sportsRetry=null;
function esportsProgress(d){
 const raw=String(d.score??'').trim(),fields=raw.split('|').map(x=>x.trim());
 const best=raw.match(/\bBO\s*([13579])\b/i);
 if(!best)return null;
 const n=Number(best[1]),wins=Math.floor(n/2)+1;
 const series=fields.length>=3?fields[fields.length-2].match(/^(\d+)-(\d+)$/):null;
 const map=String(d.period??'').match(/^(\d+)\s*\/\s*(\d+)$/)||String(d.elapsed??'').match(/^(\d+)\s*\/\s*(\d+)$/);
 const a=series?Number(series[1]):null,b=series?Number(series[2]):null;
 const valid=a!==null&&b!==null&&a<=wins&&b<=wins&&a+b<=n;
 const current=map&&Number(map[2])===n&&Number(map[1])>=1&&Number(map[1])<=n?Number(map[1]):null;
 const rounds=fields[0].match(/^(\d{1,3})-(\d{1,3})$/);
 const pct=d.ended===true?100:valid?Math.round(100*Math.max(a,b)/wins):null;
 return [valid?a+'-'+b:'',current?'Map '+current+'/'+n:'','BO'+n,rounds?'Rounds '+Number(rounds[1])+'-'+Number(rounds[2]):'',pct===null?'': '('+pct+'%)',d.ended===true?'Ended':''].filter(Boolean).join(' · ');
}
function sportsProgress(m,d){
 const esports=esportsProgress(d);if(esports!==null)return esports;
 const period=String(d.period??'').trim().toUpperCase(),elapsed=String(d.elapsed??'').trim(),league=String(d.leagueAbbreviation||d.league||m.sports_slug?.split('-')[0]||'').toLowerCase();
 let parts=[d.score!=null?String(d.score):'',period,elapsed].filter(Boolean);
 let p=null;
 const clock=elapsed.match(/^(\d{1,3}):(\d{2})$/),minute=elapsed.match(/^(\d{1,3})(?:['′])?$/);
 const seconds=clock&&Number(clock[2])<60?Number(clock[1])*60+Number(clock[2]):null;
 const sport=String(m.sport_label||m.category||'').toLowerCase();
 const college=/^(ncaab|ncaamb|cbb|ncaaw|ncaawb|wcbb|ncaawbb|ncaam)$/.test(league)||/^(ncaab|ncaamb|cbb|ncaaw|ncaawb|wcbb|ncaawbb|ncaam)-/i.test(m.sports_slug||'')||sport.startsWith('ncaa');
 const basketball=college||sport==='basketball'||/^(nba|wnba|euroleague|eurocup|fiba)$/.test(league);
 const soccer=!basketball&&/^(1H|2H|HT|HALFTIME)$/.test(period);
 if(soccer){const t=seconds!==null?seconds/60:minute?Number(minute[1]):null;if(period==='HT'||period==='HALFTIME')p=50;else if(t!==null&&t<=90&&(period!=='2H'||t>=45))p=100*(90-t)/90}
 else {const rules={nba:[4,12],wnba:[4,10],nfl:[4,15],nhl:[3,20],euroleague:[4,10],eurocup:[4,10],fiba:[4,10]};
 const half=period.match(/^(?:H([12])|([12])H)$/);
 const rule=college?(half?[2,20]:[4,10]):rules[league]||(basketball&&half?[2,20]:null);
 const match=half&&basketball?[half[0],half[1]||half[2]]:period.match(/^(?:Q|P|PERIOD\s*)([1-4])$/);if(basketball&&period==='HT')p=50;if(rule&&match&&seconds!==null&&Number(match[1])<=rule[0]&&seconds<=rule[1]*60)p=100*((rule[0]-Number(match[1]))*rule[1]*60+seconds)/(rule[0]*rule[1]*60)}
 const score=d.score!=null?String(d.score):'';
 const gameClock=soccer?(period==='HT'||period==='HALFTIME'?'HT':minute?Number(minute[1])+'′': [period,elapsed].filter(Boolean).join(' ')):[period,elapsed].filter(Boolean).join(' ');
 const pct=d.ended===true?'100%':p===null?'—':Math.round(Math.max(0,Math.min(100,100-p)))+'%';
 return [score,gameClock?gameClock+' ('+pct+')':pct,d.ended===true?'Ended':''].filter(Boolean).join(' · ');
}
function sportsKey(m){return m.sports_game_id?'id:'+m.sports_game_id:'slug:'+m.sports_slug}
function sportsData(m){return {...m.sports_initial,...(sportsUpdates.get(sportsKey(m))||sportsUpdates.get('slug:'+m.sports_slug)||{})}}
function refreshSports(){for(const [el,item] of sportsNodes){if(!el.isConnected){sportsNodes.delete(el);continue}const d=sportsData(item.m);if(item.paint){item.paint();continue}el.textContent=item.format(sportsProgress(item.m,d)+(d._received&&Date.now()-d._received>120000?' · Data delayed':''))}}
function connectSports(){if(sportsSocket||!sportsNodes.size||typeof WebSocket!=='function')return;try{const ws=new WebSocket('wss://sports-api.polymarket.com/ws');sportsSocket=ws;ws.onmessage=e=>{if(e.data==='ping'){ws.send('pong');return}try{const d=JSON.parse(e.data);if(!d||typeof d!=='object'||(!d.slug&&!d.gameId))return;const raw=d;const merged={...(d.slug?sportsUpdates.get('slug:'+d.slug):{}),...(d.gameId?sportsUpdates.get('id:'+d.gameId):{}),...d,_received:Date.now(),_raw:raw};if(d.slug)sportsUpdates.set('slug:'+d.slug,merged);if(d.gameId)sportsUpdates.set('id:'+d.gameId,merged);while(sportsUpdates.size>2000)sportsUpdates.delete(sportsUpdates.keys().next().value);refreshSports();scheduleLiveSort()}catch{}};ws.onerror=()=>ws.close();ws.onclose=()=>{if(sportsSocket===ws)sportsSocket=null;clearTimeout(sportsRetry);sportsRetry=setTimeout(()=>{refreshSports();connectSports()},5000)}}catch{}}
setInterval(refreshSports,15000);
function timeRemainingPercent(m,now=Date.now()){if(m.time_mode==='Active'||m.time_mode==='Live'){const start=Date.parse(m.start_date),end=Date.parse(m.expected_end_date);if(Number.isFinite(start)&&Number.isFinite(end)&&start<end)return Math.max(0,Math.min(100,(end-now)/(end-start)*100))}return Number.isFinite(m.time_remaining)?m.time_remaining:null}
function remainingTimeLabel(m,now=Date.now()){const remaining=timeRemainingPercent(m,now);if(remaining!==null)return remaining<=0?'(—)':remaining<1?'(<1%)':'('+Math.round(remaining)+'%)';const end=Date.parse(m.end_date),start=Date.parse(m.start_date),label=m.priority_label;if(label==='Live')return sportsProgress(m,sportsData(m));if(!Number.isFinite(end))return 'Remaining: —';const late=Math.max(0,now-end);const elapsed=late>=86400000?Math.floor(late/86400000)+'d '+Math.floor(late%86400000/3600000)+'h':late>=3600000?Math.floor(late/3600000)+'h '+Math.floor(late%3600000/60000)+'m':Math.floor(late/60000)+'m';if(label==='Awaiting Resolution'||label==='Overdue'||now>=end)return '(100%)'+(late>0?' · +'+elapsed:'');if(!Number.isFinite(start)||start>=end)return 'Remaining: —';const p=Math.max(0,Math.min(100,(end-now)/(end-start)*100));return '('+Math.round(100-p)+'%)'}
function compactMoney(v){if(!Number.isFinite(v))return '—';const a=Math.abs(v);for(const [n,s] of [[1e9,'B'],[1e6,'M'],[1e3,'K']])if(a>=n)return '$'+Number((v/n).toFixed(1))+s;return '$'+v.toLocaleString('en-US',{maximumFractionDigits:2})}
function compactEnd(value,now=new Date()){if(typeof value!=='string')return '—';const dateOnly=/^\d{4}-\d{2}-\d{2}$/.test(value);const d=new Date(dateOnly?value+'T00:00:00':value);if(!Number.isFinite(d.getTime()))return '—';const pad=n=>String(n).padStart(2,'0');const day=pad(d.getDate())+'.'+pad(d.getMonth()+1)+(d.getFullYear()===now.getFullYear()?'':'.'+d.getFullYear());if(dateOnly)return day;const clock=pad(d.getHours())+':'+pad(d.getMinutes());return d.toDateString()===now.toDateString()?clock:day+' '+clock}
function discoveryEventMetrics(event){const contracts=mergeSnapshotContracts(event.contracts);const volumes=contracts.map(c=>c.discovery_metrics?.volume24h);const ends=contracts.map(c=>Date.parse(c.discovery_metrics?.end_date)).filter(Number.isFinite);return {...event.discovery_metrics,volume24h:volumes.length&&volumes.every(Number.isFinite)?volumes.reduce((a,b)=>a+b,0):null,end_date:ends.length?new Date(Math.min(...ends)).toISOString():event.discovery_metrics?.end_date,market_count:contracts.length}}
function discoveryGameProgress(m,d,now=Date.now()){
const kind=[d.leagueAbbreviation,d.league,d.liveState?.sport,m.sport_label].filter(Boolean).join(' ').toLowerCase(),period=String(d.period??'').toUpperCase(),elapsed=String(d.elapsed??'').trim();
const pct=(v,approx=false)=>Number.isFinite(v)&&v>=0?(approx?'≈':'')+Math.min(approx?99:100,Math.round(v))+'%':'';
const clock=/^(\d{1,2}):([0-5]\d)$/.exec(elapsed),remaining=clock?Number(clock[1])+Number(clock[2])/60:NaN;
const soccer=/soccer|football|\bepl\b|\bucl\b|laliga|bundesliga|serie-a/.test(kind)&&!/american|nfl|ncaa|cfl|australian/.test(kind);
if((soccer||/^[12]H$/.test(period)&&!/basketball|ncaa/.test(kind))&&/^[12]H$/.test(period)&&/^\d{1,3}(?:\+\d+)?$/.test(elapsed)){const minute=Number(elapsed.split('+')[0]);if((period==='1H'&&minute<=45)||(period==='2H'&&minute>=45&&minute<=90))return pct(minute/90*100)}
let length=0,count=0,prefix='';
if(/\bnba\b/.test(kind)){length=12;count=4;prefix='Q'}else if(/wnba|euroleague|fiba|ncaaw/.test(kind)){length=10;count=4;prefix='Q'}else if(/ncaab|ncaa-mbb/.test(kind)){length=20;count=2;prefix='H'}else if(/nfl|ncaaf|cfl/.test(kind)){length=15;count=4;prefix='Q'}else if(/nhl|khl|ice.hockey/.test(kind)){length=20;count=3;prefix='P'}
const index=Number(period.slice(1));if(length&&period[0]===prefix&&period.length===2&&Number.isInteger(index)&&index>=1&&index<=count&&remaining>=0&&remaining<=length)return pct(((index-1)*length+length-remaining)/(length*count)*100);
const innings=/^(?:TOP|BOT(?:TOM)?)[ -]?(\d+)$/i.exec(period);if(/baseball|mlb/.test(kind)&&innings&&Number(innings[1])>=1&&Number(innings[1])<=9)return pct(((Number(innings[1])-1)*2+(/^BOT/.test(period)?1:0))/18*100,true);
const series=/\|(\d+)-(\d+)\|Bo(\d+)$/i.exec(String(d.score??'')),bo=series?Number(series[3]):0,maps=series?Number(series[1])+Number(series[2]):0;
let duration=0;
if(/table.tennis/.test(kind))duration=45;else if(/tennis/.test(kind))duration=150;else if(/volleyball/.test(kind))duration=120;else if(/dota|counter.strike|cs2|valorant/.test(kind))duration=180;else if(/league.of.legends|\blol\b/.test(kind))duration=150;else if(soccer)duration=120;else if(/\bnba\b/.test(kind))duration=150;else if(/wnba|euroleague|basketball/.test(kind))duration=120;else if(/nhl|ice.hockey/.test(kind))duration=165;else if(/nfl|ncaaf/.test(kind))duration=195;else if(/baseball|mlb/.test(kind))duration=180;else if(/cricket.*t20|t20.*cricket/.test(kind))duration=210;
if(series&&duration&&[1,3,5,7].includes(bo))duration*=bo/3;
const raw=d.gameStartTime||m.game_start_time,start=typeof raw==='string'?Date.parse(raw.replace(' ','T').replace(/\+00$/,'Z')):NaN;
if(duration&&Number.isFinite(start)&&now>=start)return pct(Math.max((now-start)/60000/duration*100,bo?maps/bo*100:0),true);
if(series&&[1,3,5,7].includes(bo)&&maps>0&&maps<bo)return pct(maps/bo*100,true);
return '';
}
function discoveryScoreParts(d){const parts=[d.score,d.period,d.elapsed,d.turn].filter(v=>v!==null&&v!==undefined&&v!=='').map(String);const state=d.liveState;if(!state||typeof state!=='object')return parts.join(' · ');const seen=new Set();const walk=(obj,path='')=>{if(!obj||typeof obj!=='object')return;const paired=new Set();for(const [k,v] of Object.entries(obj)){if(k.startsWith('home')&&k.length>4&&Object.hasOwn(obj,'away'+k.slice(4))&&v!=null&&obj['away'+k.slice(4)]!=null&&typeof v!=='object'&&typeof obj['away'+k.slice(4)]!=='object'){const other='away'+k.slice(4),label=k.slice(4);parts.push((label==='Points'&&state.sport==='tennis'?'':label+': ')+String(v)+'-'+String(obj[other]));paired.add(k);paired.add(other)}}for(const [k,v] of Object.entries(obj)){if(paired.has(k)||['sport','serving','tiebreak','status'].includes(k)||v==null||v==='')continue;if(typeof v==='object'){walk(v,path+k+'.');continue}const label=k==='serving'?'Serve':k;const key=path+k;if(!seen.has(key)){seen.add(key);parts.push(label+': '+String(v))}}};walk(state);return parts.join(' · ')}
function discoveryMetricsLine(metrics,filters={},positions=[]){if(!metrics)return null;const el=document.createElement('small');el.className='result-discovery-meta';const first=document.createElement('span'),second=document.createElement('span');first.style.display=second.style.display='block';el.append(first,second);const details=document.createElement('details'),summary=document.createElement('summary'),rawData=document.createElement('pre');summary.textContent='Sports Data';rawData.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;max-height:320px;overflow:auto';details.append(summary,rawData);details.addEventListener('click',e=>e.stopPropagation());const num=(v,d=2)=>Number.isFinite(v)?v.toLocaleString('en-US',{maximumFractionDigits:d}):'—';const prices=positions.map(p=>p.price).filter(Number.isFinite).map(p=>p*100);const price=prices.length?(num(Math.min(...prices))+(Math.min(...prices)!==Math.max(...prices)?'–'+num(Math.max(...prices)):'')+'%'):'—';const values={volume:'Vol: '+compactMoney(metrics.volume24h),liquidity:'Liquidity: '+compactMoney(metrics.liquidity),spread:'Spread: '+(Number.isFinite(metrics.spread_cents)?num(metrics.spread_cents,4)+'¢':'—'),price:'Price: '+price,change:'Change 24h: '+(Number.isFinite(metrics.change)?num(metrics.change)+' pp':'—'),end:compactEnd(metrics.end_date)};const effective=compactEnd(metrics.end_date);const statusLine=()=>effective==='—'?'':'End Date: '+effective;const paintStatus=()=>{first.replaceChildren();const d=sportsData(metrics),live=Number.isInteger(metrics.market_count)&&discoveryIsLive(metrics);if(details.open)paintRaw();const add=(value,color,weight)=>{if(!value)return;if(first.childNodes.length)first.append(document.createTextNode(' · '));const span=document.createElement('span');span.textContent=value;if(color)span.style.color=color;if(weight)span.style.fontWeight=weight;first.append(span)};if(live){add(['● LIVE',discoveryScoreParts(d),discoveryGameProgress(metrics,d)].filter(Boolean).join(' · '),'#34d399','700');if(d._received&&Date.now()-d._received>120000)add('Data delayed')}add(statusLine())};const paintRaw=()=>{const d=sportsData(metrics);const {_received,_raw,...merged}=d;rawData.textContent=JSON.stringify({gamma:metrics.sports_initial||{},websocket:_raw||null,merged},null,2)};details.addEventListener('toggle',()=>{if(details.open)paintRaw()});paintStatus();second.textContent=[metrics.sport_label||metrics.category||'Unknown',...(Number.isInteger(metrics.market_count)?['volume']:['volume','price','spread','liquidity','change']).filter(k=>Object.hasOwn(filters,k)).map(k=>values[k]),...(Number.isInteger(metrics.market_count)?[metrics.market_count+' '+(metrics.market_count===1?'Market':'Markets')]:[])].join(' · ');if(Number.isInteger(metrics.market_count)&&(metrics.sports_slug||metrics.sports_game_id)){el.append(details);sportsNodes.set(first,{m:metrics,format:statusLine,paint:paintStatus});connectSports()}if(!Number.isInteger(metrics.market_count)){first.textContent=[statusLine(),...['volume','price','spread','liquidity','change'].filter(k=>Object.hasOwn(filters,k)).map(k=>values[k])].filter(Boolean).join(' · ');second.remove()}el.title='Polymarket search snapshot; not a live quote';return el}
function polyResultLink(url){if(!validPolyLink(url))return null;const a=document.createElement('a');a.className='market-link';a.href=url;a.target='_blank';a.rel='noopener noreferrer';a.textContent='Polymarket ↗';a.onclick=e=>e.stopPropagation();return a}
function createDiscoveryEventButton(event,payload){const card=document.createElement('div');card.className='discovery-event-card';const b=document.createElement('button');b.type='button';const line=document.createElement('span');line.className='result-line';const name=document.createElement('span');name.className='result-name';name.textContent=event.label;const arrow=document.createElement('span');arrow.textContent='›';line.append(name,arrow);b.append(line);const contracts=event.contracts||[],representative=contracts.find(c=>c.question===event.matching_contract)||contracts[0];const positions=representative?.positions||[];const meta=discoveryMetricsLine(discoveryEventMetrics(event),JSON.parse(payload).filters,positions);if(meta)b.append(meta);b.onclick=()=>openPolyEvent({...event,discovery:payload});card.append(b);const link=polyResultLink(positions.find(p=>validPolyLink(p.market_url))?.market_url||contracts.flatMap(c=>c.positions).find(p=>validPolyLink(p.market_url))?.market_url);if(link)card.append(link);return card}
let resultSortContext=null;
function resultPriority(e){const n=['Live','Active'].indexOf(e.discovery_metrics?.notification_status||e.discovery_metrics?.priority_label);return n<0?null:n}
function resultMetric(e,key,dir){const m=e.discovery_metrics||{};if(key==='volume24h')return discoveryEventMetrics(e).volume24h;if(key==='time_remaining')return m.time_mode==='Live'?(liveRemaining(e)??timeRemainingPercent(m)):timeRemainingPercent(m);if(key==='priority')return resultPriority(e);if(key==='end'){const t=Date.parse(discoveryEventMetrics(e).end_date);return Number.isFinite(t)?t/1000:null}if(key==='price'){const prices=(e.contracts||[]).flatMap(c=>c.positions.map(p=>p.price)).filter(Number.isFinite);return prices.length?(dir==='asc'?Math.min(...prices):Math.max(...prices)):null}return Number.isFinite(m[key])?m[key]:null}
function liveRemaining(e){const m=e.discovery_metrics||{},d=sportsData(m);if(d._received&&Date.now()-d._received>120000)return null;const match=sportsProgress(m,d).match(/\((\d{1,3})%\)/);return match?100-Number(match[1]):null}
function resultScore(e){const m=e.discovery_metrics||{},d=sportsData(m);return ['string','number'].includes(typeof d.score)&&String(d.score).trim()!==''}
function resultStart(e){const m=e.discovery_metrics||{},t=Date.parse(m.game_start_time);return (sportsData(m).live===true||m.notification_status==='Live')&&Number.isFinite(t)?t/1000:resultMetric(e,'end','asc')}
function discoveryIsLive(m){const d=sportsData(m||{});return d.ended!==true&&(typeof d.live==='boolean'?d.live:(m?.notification_status||m?.priority_label)==='Live')}
function sortFoundResults(items){const key=$('resultSortKey').value,dir=$('resultSortDir').value;const cmp=(x,y,d)=>x==null?(y==null?0:1):y==null?-1:(x-y)*(d==='asc'?1:-1);return items.filter(e=>!['Awaiting Resolution','Overdue'].includes(e.discovery_metrics?.notification_status||e.discovery_metrics?.priority_label)).sort((a,b)=>(key==='end'?Number(discoveryIsLive(b.discovery_metrics))-Number(discoveryIsLive(a.discovery_metrics)):0)||cmp(resultMetric(a,key,dir),resultMetric(b,key,dir),dir))}

let liveSortTimer=null;
function scheduleLiveSort(){if(liveSortTimer!==null)return;liveSortTimer=setTimeout(()=>{liveSortTimer=null;const c=resultSortContext;if(c&&c.gen===searchId&&!$('results').hidden)showDiscoveryEvents(...c.args)},1000)}
const savedResultSort=rawRead('resultSortPreferences',{})||{};
if(Array.from($('resultSortKey').options).some(o=>!o.disabled&&o.value===savedResultSort.key))$('resultSortKey').value=savedResultSort.key;else $('resultSortKey').value='volume24h';
if(['asc','desc'].includes(savedResultSort.direction))$('resultSortDir').value=savedResultSort.direction;
$('resultSortDir').disabled=$('resultSortKey').value==='time_remaining';if($('resultSortDir').disabled)$('resultSortDir').value='asc';
for(const id of ['resultSortKey','resultSortDir'])$(id).addEventListener('change',()=>{if($('resultSortKey').value==='time_remaining')$('resultSortDir').value='asc';$('resultSortDir').disabled=$('resultSortKey').value==='time_remaining';rawStore('resultSortPreferences',{key:$('resultSortKey').value,direction:$('resultSortDir').value});if(resultSortContext&&resultSortContext.gen===searchId)showDiscoveryEvents(...resultSortContext.args)});
function showDiscoveryEvents(items,config,payload,rendered){
 resultSortContext={gen:searchId,args:[items,config,payload,rendered]};$('resultSort').hidden=!items.length;const root=$('results'),ordered=sortFoundResults(config.api_order?items:sortDiscovery(items,config)),wanted=new Set();let anchor=root.firstChild;
 for(const event of ordered){
  const key=discoveryEventKey(event);wanted.add(key);let entry=rendered.get(key);
  // Only rebuild a row if its visible event data changed. Reuse unchanged DOM nodes and preserve scrolling.
  const signature=JSON.stringify([event.event_id,event.label,event.category,event.match_count,event.matching_contract,event.discovery_metrics,event.contracts]);
  if(!entry||entry.signature!==signature){const node=createDiscoveryEventButton(event,payload);if(entry&&entry.node.parentNode===root){if(anchor===entry.node)anchor=node;root.replaceChild(node,entry.node)}entry={node,signature};rendered.set(key,entry)}
  if(entry.node!==anchor)root.insertBefore(entry.node,anchor);
  anchor=entry.node.nextSibling;
 }
 for(const [key,entry] of rendered)if(!wanted.has(key)){entry.node.remove();rendered.delete(key)}
 root.hidden=!ordered.length||!$('polyPositions').hidden;
}
let activeManualSearch=null,activeKaggleJob=null;
const searchEngineKey='marketlab-search-engines-v1';
let searchEngines={kaggle:true};try{const saved=JSON.parse(localStorage.getItem(searchEngineKey));if(saved&&typeof saved.kaggle==='boolean')searchEngines.kaggle=saved.kaggle}catch{}
$('searchKaggleEnabled').checked=searchEngines.kaggle;
$('searchKaggleEnabled').onchange=()=>{searchEngines.kaggle=$('searchKaggleEnabled').checked;try{localStorage.setItem(searchEngineKey,JSON.stringify(searchEngines))}catch{}};
$('searchSettingsToggle').onclick=()=>{const p=$('searchSettingsPanel');p.hidden=!p.hidden;$('searchSettingsToggle').setAttribute('aria-expanded',String(!p.hidden))};
async function searchPolyDiscovery(q,gen){
 rawStore('automationSearchQuery',q||'');
 let payload;try{payload=discoveryPayload();if(q)payload=JSON.stringify({...JSON.parse(payload),api_order:false})}catch(e){status(e.message,true);return}
 const config=JSON.parse(payload),eventPayload=payload;
 window.marketlabAutomation?.startManual();window.marketlabAutomation?.update();
 $('resultSort').hidden=true;resultSortContext=null;const found=new Map(),seen=new Set(),rendered=new Map();let cursor='',scanned=0,first=true;const controller=new AbortController();discoveryController=controller;setDiscoveryRunning(true);$('results').hidden=true;$('results').replaceChildren();status('Searching…');
 try{const mode=searchEngines.kaggle?await api('/api/kaggle-search/enabled',undefined,controller.signal):{enabled:false};if(gen!==searchId)return;if(mode.enabled){const job=crypto.randomUUID();activeKaggleJob=job;const searchStarted=Date.now();let batchIndex=0;await api('/api/kaggle-search/start',{id:job,q,filters:payload},controller.signal);while(gen===searchId){await new Promise(r=>setTimeout(r,2000));if(gen!==searchId)return;const data=await api('/api/kaggle-search/status/'+job,undefined,controller.signal);if(gen!==searchId)return;if(data.state==='done'){showDiscoveryEvents(data.items,config,eventPayload,rendered);status(data.items.length+' matching events');return}if(data.state!=='pending')throw Error(data.detail||'Kaggle search '+data.state);if(Array.isArray(data.batches)){for(const batch of data.batches.slice(batchIndex)){for(const item of batch){const key=discoveryEventKey(item);found.set(key,mergeDiscoveryEvent(found.get(key),item,config))}}if(data.batches.length>batchIndex){batchIndex=data.batches.length;showDiscoveryEvents([...found.values()],config,eventPayload,rendered)}}const p=data.progress;const elapsed=Math.floor((Date.now()-searchStarted)/1000);const clock=Math.floor(elapsed/60)+':'+String(elapsed%60).padStart(2,'0');status(p?'Kaggle · '+(p.stage==='finalizing'?'Finalizing':'Scanning')+' · '+p.scanned.toLocaleString()+' '+(p.unit==='contracts'?'contracts':p.unit==='events'?'events':'items')+' checked · '+p.matches.toLocaleString()+' matching events · '+p.rate.toLocaleString()+'/s · '+clock:'Kaggle · Waiting for progress · '+clock)}return}do{const started=Date.now();const data=await api('/api/polymarket/discover?'+new URLSearchParams({q,filters:payload,cursor,include_categories:'true'}),undefined,controller.signal);if(gen!==searchId)return;if(!Array.isArray(data.items))throw Error('Invalid search response');for(const item of data.items){const key=discoveryEventKey(item);found.set(key,mergeDiscoveryEvent(found.get(key),item,config))}scanned+=Number(data.scanned)||0;if(first||data.items.length)showDiscoveryEvents([...found.values()],config,eventPayload,rendered);first=false;status('Searching… '+found.size+' events · '+scanned+' '+(data.scan_unit==='contracts'?'contracts':'events')+' checked');if(data.page_error)throw Error(data.page_error);cursor=data.next_cursor||'';if(cursor&&seen.has(cursor))throw Error('Repeated search page');seen.add(cursor);if(cursor)await new Promise(resolve=>setTimeout(resolve,Math.max(0,Math.max(650,Number(data.delay_ms)||650)-(Date.now()-started))));if(gen!==searchId)return}while(cursor);
 status(found.size?found.size+' matching events':'No matching events found.');
 }catch(err){if(gen===searchId)status(err.message+(found.size?' · partial results retained':''),true)}finally{if(gen===searchId){activeKaggleJob=null;window.marketlabAutomation?.stopManual();stopDiscoveryUI()}}
}

let polyEvent=null,polyDetailId=0;
function closePolyPositions(){++polyDetailId;polyEvent=null;$('polyPositions').hidden=true;$('polyContracts').replaceChildren();$('polyFilter').value=''}
function selectPolyPosition(item){selected={source:'polymarket',id:String(item.id),label:String(item.label),condition:String(item.condition||''),market_url:item.market_url,end_date:item.end_date};rememberMarket(selected,$('interval').value);$('query').blur();closePolyPositions();$('results').hidden=!$('results').childElementCount;loadMarket(true)}
function renderPolyContracts(){const box=$('polyContracts');box.replaceChildren();if(!polyEvent)return;const q=$('polyFilter').value.trim().toLowerCase();const contracts=polyEvent.contracts.filter(m=>!m.closed&&[m.question,m.group,...m.positions.map(v=>v.outcome)].join(' ').toLowerCase().includes(q));for(const m of contracts){const card=document.createElement('div');card.className='position-card';const title=document.createElement('div');title.className='position-title';title.textContent=m.question;const buttons=document.createElement('div');buttons.className='position-buttons';for(const v of m.positions){const b=document.createElement('button');b.type='button';const label=document.createElement('span');label.textContent=v.outcome;const price=document.createElement('strong');price.className='result-price';price.textContent=Number.isFinite(v.price)?(v.price*100).toLocaleString('en-US',{maximumFractionDigits:2})+'%':'—';b.append(label,price);b.onclick=()=>selectPolyPosition(v);buttons.append(b)}card.append(title);const meta=discoveryMetricsLine(m.discovery_metrics,JSON.parse(polyEvent.discovery||'{}').filters||discoveryState.filters,m.positions);if(meta)card.append(meta);const link=polyResultLink(m.positions.find(p=>validPolyLink(p.market_url))?.market_url);if(link)card.append(link);card.append(buttons);box.append(card)}if(!contracts.length){const empty=document.createElement('div');empty.className='muted';empty.textContent='No matching positions';box.append(empty)}}
async function openPolyEvent(event){$('query').blur();$('results').hidden=true;closePolyPositions();const gen=polyDetailId;$('polyEventTitle').textContent=event.label;$('polyPositions').hidden=false;if(Array.isArray(event.contracts)){polyEvent={...event,contracts:event.contracts};$('polyEventTitle').textContent=event.label+' · Search snapshot';renderPolyContracts();return}status('Loading positions…');try{const data=await api('/api/polymarket/event/'+encodeURIComponent(event.event_id)+'?'+new URLSearchParams({grouped:'true',...(event.discovery?{filters:event.discovery}:{})}));if(gen!==polyDetailId||$('source').value!=='polymarket')return;if(!Array.isArray(data.contracts))throw Error('Invalid event response');polyEvent=data;renderPolyContracts();if(!discoveryRunning)status(data.partial_related?'Some related markets could not be loaded.': '',!!data.partial_related)}catch(err){if(gen===polyDetailId&&!discoveryRunning)status(err.message,true)}}
async function searchPolyEvents(q,gen){if(q&&q.length<2){$('results').hidden=true;status();return}status(q?'Searching…':'Loading events…');$('results').hidden=true;try{const list=await api('/api/polymarket/events?q='+encodeURIComponent(q));if(gen!==searchId||$('source').value!=='polymarket')return;const results=$('results');results.replaceChildren();if(!Array.isArray(list)||!list.length){status('No matching events found.');return}for(const event of list.filter(e=>!e.closed)){const b=document.createElement('button');b.type='button';const line=document.createElement('span');line.className='result-line';const name=document.createElement('span');name.className='result-name';name.textContent=event.label;const arrow=document.createElement('span');arrow.textContent='›';line.append(name,arrow);b.append(line);b.onclick=()=>openPolyEvent(event);results.append(b)}results.hidden=false;status('')}catch(err){if(gen===searchId)status(err.message,true)}}
$('polyFilter').addEventListener('input',renderPolyContracts);
$('polyBack').onclick=()=>{closePolyPositions();$('results').hidden=!$('results').childElementCount};
function scheduleSearch(){$('resultSort').hidden=true;resultSortContext=null;closePolyPositions();clearTimeout(searchTimer);++searchId;stopDiscoveryUI();$('results').hidden=true;if($('source').value==='polymarket'){status();return}if(!discoveryConfigured())searchTimer=setTimeout(searchMarkets,350)}
$('query').addEventListener('input',scheduleSearch);
$('query').addEventListener('focus',()=>{if($('source').value==='polymarket')return;closePolyPositions();clearTimeout(searchTimer);++searchId;$('query').value='';$('results').hidden=true;$('results').replaceChildren();stopDiscoveryUI();if(!discoveryConfigured())searchMarkets();setTimeout(()=>{if(document.activeElement===$('query'))$('query').scrollIntoView({block:'nearest',inline:'nearest'})},250)});
$('query').addEventListener('click',()=>{if($('source').value==='polymarket')return;if(!$('query').value.trim()&&$('results').hidden&&!$('status').textContent.includes('Loading top markets')&&!discoveryConfigured())searchMarkets()});
$('query').addEventListener('keydown',e=>{if(e.key==='Escape'){if(discoveryRunning){cancelDiscovery();return}closePolyPositions();clearTimeout(searchTimer);++searchId;stopDiscoveryUI();$('results').hidden=true;status()}});
$('searchForm').onsubmit=e=>{e.preventDefault();if(discoveryRunning){cancelDiscovery();return}clearTimeout(searchTimer);searchMarkets(true)};
document.addEventListener('click',e=>{if($('source').value==='polymarket')return;if(!e.target.closest('.market')){clearTimeout(searchTimer);++searchId;stopDiscoveryUI();$('results').hidden=true;closePolyPositions()}});
function marketURL(m){const interval=$('interval').value,p=new URLSearchParams();if(m.source==='kraken'){p.set('pair',m.id);p.set('interval',interval)}else if(m.source==='polymarket'){p.set('token',m.id);p.set('fidelity',interval);if(m.condition)p.set('condition',m.condition)}else{p.set('conid',m.id);const bar=({'1':'1min','5':'5min','15':'15min','60':'1h','1440':'1d','1D':'1d'})[interval]||interval;p.set('bar',bar);p.set('period',bar==='1d'?'1y':bar==='1h'?'1m':'1w')}return '/api/'+m.source+'?'+p}
async function loadMarket(reset=true,silent=false){if(!selected){if(!silent)status('Select a market first.',true);return}if(silent&&loading)return;const m=selected,gen=++loadId,oldRows=rows,wasLatest=!oldRows.length||view.right>=oldRows.length-.5,anchor=oldRows[Math.max(0,Math.min(oldRows.length-1,Math.ceil(view.right)-1))]?.time,oldKind=kind;loading=true;refreshRunning=true;indicatorError='';++indId;if(reset){stopQuotePolling();partialLast=false;dataUpdatedAt=0;indicatorUpdatedAt=0}refreshLabel();if(!silent)status('Loading market…');if(reset){saveChartView();viewContext=null;rows=[];values={};quote=null;quotePreview=null;crosshair=null;paneViews.clear();clearAvailability();$('empty').textContent='Loading market…';draw();startQuotePolling();scheduleMarket()}try{const j=await api(marketURL(m));if(gen!==loadId)return;if(!Array.isArray(j.rows))throw Error('Invalid market response.');const latestAtCommit=!oldRows.length||view.right>=oldRows.length-.5,anchorAtCommit=oldRows[Math.max(0,Math.min(oldRows.length-1,Math.ceil(view.right)-1))]?.time;dataUpdatedAt=Number(j.updated)||Date.now()/1000;indicatorUpdatedAt=0;const clean=j.rows.filter(r=>Number.isFinite(r.time)&&Number.isFinite(r.close)&&Number.isFinite(r.high)&&Number.isFinite(r.low));kind=j.kind;partialLast=!!j.partial_last;livePriceUnit=j.price_unit||'';volumeUnit=j.volume_unit||'';turnoverUnit=j.turnover_unit||'';barSeconds=Number(j.bar_seconds)||60;if(!liveQuoteStamp){quote=probability()&&Number.isFinite(j.quote)?j.quote:null;quotePreview=m.source==='polymarket'&&j.quote_type==='midpoint'?nextQuotePreview(quotePreview,j.quote_bucket,j.quote_time,quote):null;}if(!probability()&&clean.length<2)throw Error('Not enough valid prices.');
if(silent&&oldRows.length&&kind===oldKind){const first=clean[0]?.time??Infinity;const earlier=oldRows.filter(r=>!r.midpoint&&r.time<first);if(earlier.length)clean.unshift(...earlier)}rows=clean.slice(-5000);rememberMarket(m,$('interval').value);if(!rows.length){values={};$('empty').textContent='History unavailable at this interval';$('marketName').textContent=m.label;$('price').textContent=liveQuoteStamp?formatLivePrice():quote===null?'—':fmt(quote);refreshLabel();$('chartType').disabled=true;if(!liveQuoteStamp)setLive((j.quote_type||'No quote')+' · '+new Date((j.updated||Date.now()/1000)*1000).toLocaleTimeString(),!j.live);if(!silent||!oldRows.length)status(j.notice||'No historical observations.',true);setAvailability([],true);renderIndicators();draw();return}if(oldRows.length!==rows.length||oldRows.some((r,i)=>r.time!==rows[i]?.time))values={};if(reset||!oldRows.length){values={};resetView();restoreChartView(m,$('interval').value)}else{view.count=clamp(view.count,Math.min(5,rows.length),rows.length);if(latestAtCommit)view.right=rows.length;else{let i=rows.findIndex(r=>r.time>=anchorAtCommit);view.right=clamp(i<0?rows.length:i+1,view.count,rows.length)}}
$('marketName').textContent=m.label;$('price').textContent=liveQuoteStamp?formatLivePrice():m.source==='kraken'?(Number.isFinite(j.price_usdc)?fmt(j.price_usdc)+' USDC':'— USDC'):fmt(quote??rows.at(-1).close);refreshLabel();if(j.notice&&!silent)status(j.notice,true);$('chartType').disabled=false;for(const opt of $('chartType').options)opt.disabled=kind==='observations'&&['candle','heikin'].includes(opt.value);const preferredType=read('chartType','candle');if(kind==='observations'&&['candle','heikin'].includes(preferredType))$('chartType').value='line';else if([...$('chartType').options].some(o=>o.value===preferredType&&!o.disabled))$('chartType').value=preferredType;if(reset||oldKind!==kind){setAvailability([],false);renderIndicators()}draw();if(!silent&&!j.notice)status();if(!liveQuoteStamp)setLive((j.live?'● Auto refresh':j.quote_available?'● Price checked (last trade / snapshot)':'○ Historical observations')+' · '+new Date((j.updated||Date.now()/1000)*1000).toLocaleTimeString(),!j.live);await refreshIndicators();}catch(err){if(gen===loadId){if(!silent||!rows.length)status(err.message,true);if(!liveQuoteStamp)setLive('● Update unavailable · retrying',true);indicatorError='market update failed; retrying';if(!rows.length){setAvailability([],false);$('marketName').textContent=m.label;$('price').textContent=liveQuoteStamp?formatLivePrice():quote===null?'—':fmt(quote);$('info').textContent='';draw()}}}finally{if(gen===loadId){loading=false;refreshRunning=false;refreshLabel()}}}
$('interval').onchange=()=>{let v=$('interval').value;if(v==='custom'){const raw=window.prompt('Minutes (1–1440), or e.g. 2D, 3W, 2M');const n=raw===null?null:customInterval(raw);if(!n){$('interval').value=$('interval').dataset.last||'60';if(raw!==null)status('Invalid timeframe.',true);return}if(![...$('interval').options].some(o=>o.value===n))$('interval').add(new Option(intervalText(n),n),$('interval').options[$('interval').options.length-1]);$('interval').value=n;v=n}$('interval').dataset.last=v;renderTimeframes();if(selected){rememberMarket(selected,v);loadMarket(true)}};

// All providers share the same quote lifecycle, with public streaming and REST fallback.
function quoteURL(m,interval){const key=m.source==='polymarket'?'token':m.source==='kraken'?'pair':'conid';return '/api/'+m.source+'/quote?'+new URLSearchParams({[key]:m.id,fidelity:interval})}
function quoteBucket(stamp,interval){const n=Number.parseInt(interval,10);if(interval.endsWith('M')){const d=new Date(stamp*1000),m=Math.floor((d.getUTCFullYear()*12+d.getUTCMonth())/n)*n;return Date.UTC(Math.floor(m/12),m%12,1)/1000}if(interval.endsWith('W'))return Math.floor((stamp-345600)/(n*604800))*n*604800+345600;const step=n*(interval.endsWith('D')?86400:60);return Math.floor(stamp/step)*step}
function formatLivePrice(){if(!Number.isFinite(quote))return '—';if(selected?.source==='polymarket')return (quote*100).toLocaleString('en-US',{maximumFractionDigits:4})+'%';return formatMarketPrice(quoteDisplay??quote,currentSource())+(quoteCurrency?' '+quoteCurrency:'')}
function stopQuotePolling(){clearTimeout(quoteTimer);clearInterval(quoteHeartbeat);quoteTimer=null;quoteHeartbeat=null;++quoteGeneration;const socket=quoteSocket;quoteSocket=null;if(socket)try{socket.close()}catch{}liveQuoteStamp=0;quoteDisplay=null;quoteCurrency=''}
function midpoint(bid,ask){if(bid===null||ask===null||bid===undefined||ask===undefined||bid===''||ask==='')return null;const b=Number(bid),a=Number(ask);return Number.isFinite(b)&&Number.isFinite(a)&&b>=0&&a<=1&&b<=a?(b+a)/2:null}
function startQuotePolling(){
 stopQuotePolling();const gen=quoteGeneration,m=selected,interval=$('interval').value;
 if(!m||document.hidden)return;
 const valid=()=>gen===quoteGeneration&&selected===m&&$('interval').value===interval&&!document.hidden;
 let streamAt=0,wsRetryAt=0,fx=null,nativeCurrency='',wsSymbol='';
 function apply(data,stream=false){
  if(!valid()||!Number.isFinite(data.quote)||data.quote<0||(m.source==='polymarket'&&data.quote>1))return;
  const stamp=Number(data.quote_time),bucket=Number(data.quote_bucket);
  if(!Number.isFinite(stamp)||!Number.isFinite(bucket))return;
  if(stream)streamAt=Date.now();
  if(Number.isFinite(data.usdc_rate))fx=data.usdc_rate;
  if(data.price_unit)nativeCurrency=data.price_unit;
  if(data.ws_symbol)wsSymbol=data.ws_symbol;
  liveQuoteStamp=stamp;quote=data.quote;
  quoteDisplay=m.source==='kraken'&&Number.isFinite(fx)?quote*fx:quote;
  quoteCurrency=m.source==='kraken'?(Number.isFinite(fx)?'USDC':nativeCurrency):'';
  if(data.live)quotePreview=nextQuotePreview(quotePreview,bucket,stamp,quote,m.source==='polymarket'?1:Infinity);else quotePreview=null;
  $('price').textContent=formatLivePrice();
  const mode=data.live?'● Live':data.availability==='D'||data.availability==='Y'?'○ Delayed':data.availability==='Z'?'○ Frozen':'○ Quote (live unverified)';
  setLive(mode+' · '+new Date(stamp*1000).toLocaleTimeString(),!data.live);redraw();
 }
 function connect(){
  if(!valid()||m.source==='ibkr'||quoteSocket||Date.now()<wsRetryAt||typeof WebSocket!=='function'||(m.source==='kraken'&&!wsSymbol))return;
  const poly=m.source==='polymarket';
  let ws;try{ws=new WebSocket(poly?'wss://ws-subscriptions-clob.polymarket.com/ws/market':'wss://ws.kraken.com/v2')}catch{return}
  quoteSocket=ws;
  ws.onopen=()=>{if(!valid()||quoteSocket!==ws){ws.close();return}ws.send(JSON.stringify(poly?{type:'market',assets_ids:[m.id],custom_feature_enabled:true}:{method:'subscribe',params:{channel:'ticker',symbol:[wsSymbol],snapshot:true}}));if(poly)quoteHeartbeat=setInterval(()=>{if(ws.readyState===1)ws.send('PING')},10000)};
  ws.onmessage=e=>{if(!valid()||quoteSocket!==ws)return;let payload;try{payload=JSON.parse(e.data)}catch{return}const stamp=Date.now()/1000,base={quote_time:stamp,quote_bucket:quoteBucket(stamp,interval),live:true};if(poly){for(const event of Array.isArray(payload)?payload:[payload]){if(!event||typeof event!=='object')continue;let price=null;if(event.event_type==='book'&&String(event.asset_id)===m.id){const bids=(event.bids||[]).map(x=>Number(x.price)).filter(Number.isFinite),asks=(event.asks||[]).map(x=>Number(x.price)).filter(Number.isFinite);if(bids.length&&asks.length)price=midpoint(Math.max(...bids),Math.min(...asks))}else if(event.event_type==='best_bid_ask'&&String(event.asset_id)===m.id)price=midpoint(event.best_bid,event.best_ask);else if(event.event_type==='price_change'){for(const v of event.price_changes||[])if(String(v.asset_id)===m.id){const next=midpoint(v.best_bid,v.best_ask);if(next!==null)price=next}}if(price!==null)apply({...base,quote:price},true)}}else if(payload.channel==='ticker'){for(const v of payload.data||[])if(v.symbol===wsSymbol&&Number.isFinite(v.last))apply({...base,quote:v.last},true)}};
  ws.onerror=()=>{try{ws.close()}catch{}};
  ws.onclose=()=>{if(quoteSocket!==ws)return;clearInterval(quoteHeartbeat);quoteHeartbeat=null;quoteSocket=null;wsRetryAt=Date.now()+5000;streamAt=0};
 }
 async function tick(){
  if(!valid())return;
  const started=Date.now();
  try{
   connect();
   if(started-streamAt<4000&&m.source!=='kraken')return;
   const data=await api(quoteURL(m,interval));
   if(!valid())return;
   if(Number.isFinite(data.usdc_rate))fx=data.usdc_rate;
   if(data.price_unit)nativeCurrency=data.price_unit;
   if(data.ws_symbol)wsSymbol=data.ws_symbol;
   if(!Number.isFinite(data.quote)||!Number.isFinite(data.quote_time)||!Number.isFinite(data.quote_bucket))throw Error('Invalid quote');
   if(streamAt<=started)apply(data);
   connect();
  }catch(err){if(valid()&&Date.now()-streamAt>4000)setLive('○ Quote unavailable · retrying',true)}
  finally{if(valid())quoteTimer=setTimeout(tick,Math.max(250,1000-(Date.now()-started)))}
 }
 void tick()
}
function scheduleMarket(){clearTimeout(marketTimer);marketTimer=setTimeout(()=>{if(!document.hidden&&selected&&!loading)void loadMarket(false,true);scheduleMarket()},15000)}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&selected){startQuotePolling();if(!loading)loadMarket(false,true)}else stopQuotePolling();scheduleMarket()});
scheduleMarket();
function formatMarketNumber(value,source,options={}){if(!Number.isFinite(value))return '—';if(source==='polymarket')return value.toLocaleString('en-US',options);return new Intl.NumberFormat('fr-FR',{useGrouping:true,...options}).format(value).replace(/[\u00a0\u202f]/g,'\u202f')}
function formatMarketPrice(value,source){if(!Number.isFinite(value))return '—';const a=Math.abs(value),digits=a>=1||a===0?2:Math.min(14,Math.max(2,Math.ceil(-Math.log10(a))+3));return formatMarketNumber(value,source,{minimumFractionDigits:2,maximumFractionDigits:digits})}
function currentSource(){return selected?.source||$('source').value}
function fmt(p){if(!Number.isFinite(p))return '—';if(probability())return (p*100).toLocaleString('en-US',{maximumFractionDigits:4})+'%';return formatMarketPrice(p,currentSource())}
function valueLabel(p,percent=false){if(!Number.isFinite(p))return '—';if(percent)return (p*100).toLocaleString('en-US',{maximumFractionDigits:4})+'%';const a=Math.abs(p);return currentSource()==='polymarket'?p.toLocaleString('en-US',{maximumFractionDigits:a>=10?2:a>=1?3:6}):formatMarketPrice(p,currentSource())}
function dateLabel(t,full=false){const d=new Date(t*1000);if(full)return d.toISOString().slice(0,16).replace('T',' ')+' UTC';const span=rows.length&&view.count>1?(rows[Math.min(rows.length-1,Math.max(0,Math.ceil(view.right)-1))].time-rows[Math.max(0,Math.floor(view.right-view.count))].time):0;return span<86400*3?d.toISOString().slice(5,16).replace('T',' '):d.toISOString().slice(0,10)}
function resetView(){view={right:rows.length,count:Math.min(120,rows.length),autoY:true,center:0,span:1}}
function range(){const n=rows.length;if(!n)return {start:0,end:0,indices:[]};view.count=clamp(view.count,Math.min(5,n),n);view.right=clamp(view.right,view.count,n);const start=view.right-view.count,end=view.right;return {start,end,indices:Array.from({length:Math.max(0,Math.ceil(end)-Math.floor(start))},(_,i)=>Math.floor(start)+i).filter(i=>i>=0&&i<n)}}
function needsVolume(p){return !!(p.volume||p.requiresVolume)}
function isAvailable(k){return availableIndicators.has(k)}
function selectedPresets(){return active.filter(isAvailable)}
function localAvailability(){const keys=[];if(hasVolume())keys.push('volume');return keys}
function setAvailability(keys,ready){const next=new Set([...localAvailability(),...keys]);const changed=next.size!==availableIndicators.size||[...next].some(k=>!availableIndicators.has(k));const readyChanged=availabilityReady!==ready;availableIndicators=next;availabilityReady=ready;if(changed||readyChanged)updatePresetMenu();if(changed)renderIndicators()}
function clearAvailability(){availableIndicators=new Set();availabilityReady=false;updatePresetMenu();renderIndicators()}
function setup(c){const w=Math.max(120,c.clientWidth),h=Math.max(70,c.clientHeight),dpr=Math.min(window.devicePixelRatio||1,3);if(c.width!==Math.round(w*dpr)||c.height!==Math.round(h*dpr)){c.width=Math.round(w*dpr);c.height=Math.round(h*dpr)}const ctx=c.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);return {ctx,w,h}}
// Visual-only current quote candle. Never send it to the indicator engine or store it as a trade.
function nextQuotePreview(previous,bucket,stamp,price,maximum=1){
 if(!Number.isFinite(bucket)||!Number.isFinite(stamp)||!Number.isFinite(price)||price<0||price>maximum)return null;
 if(previous&&previous.time===bucket){
   if(stamp<previous.quote_time)return previous;
   return {...previous,high:Math.max(previous.high,price),low:Math.min(previous.low,price),close:price,quote_time:stamp}
 }
 return {time:bucket,open:price,high:price,low:price,close:price,quote_time:stamp,quote_preview:true}
}
function displayQuoteCandle(preview,trade){
 if(!preview)return null;
 if(trade&&trade.time===preview.time)return {...preview,open:trade.open,high:Math.max(trade.high,preview.high,trade.open,preview.close),low:Math.min(trade.low,preview.low,trade.open,preview.close)};
 return {...preview}
}
function liveQuotePreview(){return quotePreview&&quotePreview.time>=(rows.at(-1)?.time??-Infinity)&&view.right>=rows.length-.5?quotePreview:null}

function drawPlot(c,{main=false,series=[],bars=false,volume=false,baseline=null,paneKey=null}={}){const {ctx,w,h}=setup(c),p={l:10,r:w<480?73:90,t:12,b:29},pw=w-p.l-p.r,ph=h-p.t-p.b;
const preview=liveQuotePreview();
if((!rows.length&&!(main&&preview))||pw<15||ph<15)return null;
const {start,end,indices}=range(),vals=[];
const mode=main?$('chartType').value:'line';
let displayRows=rows;
const extraSlot=!!(preview&&preview.time>(rows.at(-1)?.time??-Infinity));
if(main&&preview){
 displayRows=rows.slice();
 const last=rows.at(-1),current=displayQuoteCandle(preview,last);
 if(last&&last.time===current.time)displayRows[rows.length-1]=current;
 else{displayRows.push(current);indices.push(displayRows.length-1)}
}
if(main&&bars&&mode==='heikin')displayRows=heikinRows(displayRows);
const timeRows=main?displayRows:rows;
if(main){for(const i of indices){const r=displayRows[i];if(bars)vals.push(r.low,r.high);else vals.push(r.close)}}for(const s of series)for(const i of indices)if(Number.isFinite(s.data[i]))vals.push(s.data[i]);if(volume){for(const i of indices)if(Number.isFinite(rows[i].volume))vals.push(rows[i].volume)}if(volume||baseline===0)vals.push(0);if(baseline===50)vals.push(0,100);let lo=Infinity,hi=-Infinity;for(const v of vals){if(Number.isFinite(v)){lo=Math.min(lo,v);hi=Math.max(hi,v)}}if(!Number.isFinite(lo)||!Number.isFinite(hi)){lo=0;hi=1}const pad=(hi-lo)*.08||Math.max(Math.abs(hi)*.02,.00001);lo-=pad;hi+=pad;if(main){if(view.autoY){view.center=(lo+hi)/2;view.span=hi-lo}else{lo=view.center-view.span/2;hi=view.center+view.span/2}}
if(paneKey){const v=paneViews.get(paneKey)||{autoY:true,center:0,span:1};if(v.autoY){v.center=(lo+hi)/2;v.span=hi-lo}else{lo=v.center-v.span/2;hi=v.center+v.span/2}paneViews.set(paneKey,v)}
const first=indices[0],last=indices.at(-1),timeMode=false,half=Math.max(1,barSeconds/2),t0=timeRows[first].time-half,t1=Math.max(t0+1,timeRows[last].time+half,preview?preview.time+half:-Infinity),displayEnd=end+(extraSlot?1:0),displaySpan=Math.max(1,displayEnd-start);
const x=i=>timeMode?p.l+(timeRows[i].time-t0)*pw/(t1-t0):p.l+(i+.5-start)*pw/displaySpan,y=v=>p.t+(hi-v)*ph/(hi-lo);
function nearest(f){f=clamp(f,0,1);if(!timeMode)return clamp(Math.floor(start+f*displaySpan),first,last);const t=t0+f*(t1-t0);let l=first,h=last;while(l<h){const mid=(l+h)>>1;if(timeRows[mid].time<t)l=mid+1;else h=mid}return l>first&&Math.abs(timeRows[l-1].time-t)<Math.abs(timeRows[l].time-t)?l-1:l}

ctx.font='11px system-ui';ctx.lineWidth=1;ctx.textBaseline='middle';ctx.textAlign='left';for(let j=0;j<=4;j++){const v=hi-(hi-lo)*j/4,yy=y(v);ctx.strokeStyle='#293545';ctx.beginPath();ctx.moveTo(p.l,yy);ctx.lineTo(w-p.r,yy);ctx.stroke();ctx.fillStyle='#9baabd';ctx.fillText(valueLabel(v,main&&probability()),w-p.r+5,yy)}const ticks=w<480?3:5;for(let j=0;j<ticks;j++){const fraction=j/(ticks-1),i=nearest(fraction),xx=timeMode?p.l+fraction*pw:x(i),tickTime=timeMode?Math.round(t0+fraction*(t1-t0)):timeRows[i].time;ctx.strokeStyle='#293545';ctx.beginPath();ctx.moveTo(xx,p.t);ctx.lineTo(xx,h-p.b);ctx.stroke();ctx.fillStyle='#9baabd';ctx.textAlign=j===0?'left':j===ticks-1?'right':'center';ctx.fillText(dateLabel(tickTime),clamp(xx,p.l,w-p.r),h-p.b+14)}
ctx.save();ctx.beginPath();ctx.rect(p.l,p.t,pw,ph);ctx.clip();
if(main&&bars){const width=clamp(pw/displaySpan*.72,1.5,26);for(const i of indices){const r=displayRows[i],color=r.close===r.open?'#9caec2':r.close>r.open?'#35c8a4':'#ed6575';ctx.strokeStyle=color;ctx.fillStyle=color;ctx.lineWidth=1.15;ctx.setLineDash([]);ctx.beginPath();ctx.moveTo(x(i),y(r.high));ctx.lineTo(x(i),y(r.low));ctx.stroke();const top=Math.min(y(r.open),y(r.close)),height=Math.abs(y(r.open)-y(r.close));if(height<1){ctx.beginPath();ctx.moveTo(x(i)-width/2,top);ctx.lineTo(x(i)+width/2,top);ctx.stroke()}else ctx.fillRect(x(i)-width/2,top,width,height);ctx.setLineDash([]);}}
if(volume){const width=clamp(pw/displaySpan*.68,1,18);for(const i of indices){const r=rows[i];ctx.fillStyle=r.close>=r.open?'#64cfad88':'#f17f8588';ctx.fillRect(x(i)-width/2,Math.min(y(0),y(r.volume)),width,Math.abs(y(0)-y(r.volume)))}}
if(main&&!bars&&mode==='area'&&indices.length){const gradient=ctx.createLinearGradient(0,p.t,0,h-p.b);gradient.addColorStop(0,'#26a69a66');gradient.addColorStop(1,'#26a69a03');ctx.fillStyle=gradient;ctx.beginPath();ctx.moveTo(x(indices[0]),h-p.b);for(const i of indices)ctx.lineTo(x(i),y(displayRows[i].close));ctx.lineTo(x(indices.at(-1)),h-p.b);ctx.closePath();ctx.fill()}const lines=main&&!bars?[{data:displayRows.map(r=>r.close),color:'#70d9bf'},...series]:series;for(const s of lines){ctx.strokeStyle=s.color;ctx.lineWidth=1.6;ctx.beginPath();let started=false;for(const i of indices){const v=s.data[i];if(!Number.isFinite(v)){started=false;continue}if(started)ctx.lineTo(x(i),y(v));else ctx.moveTo(x(i),y(v));started=true}ctx.stroke()}
if(main&&!bars&&preview){const i=indices.at(-1);ctx.fillStyle='#70d9bf';ctx.beginPath();ctx.arc(x(i),y(displayRows[i].close),3,0,Math.PI*2);ctx.fill()}

if(main&&crosshair){const i=nearest((crosshair.x-p.l)/pw),xx=x(i),yy=clamp(crosshair.y,p.t,h-p.b);ctx.setLineDash([4,4]);ctx.strokeStyle='#899bb4';ctx.beginPath();ctx.moveTo(xx,p.t);ctx.lineTo(xx,h-p.b);ctx.moveTo(p.l,yy);ctx.lineTo(w-p.r,yy);ctx.stroke();ctx.setLineDash([]);const r=displayRows[i];$('cursorInfo').textContent=dateLabel(r.time,true)+' · '+(r.quote_preview?'Live quote preview · '+fmt(preview?.close??r.close)+' (not executed trade OHLC)':kind==='observations'?'Price '+fmt(r.close):'O '+fmt(r.open)+'  H '+fmt(r.high)+'  L '+fmt(r.low)+'  C '+fmt(r.close))}
ctx.restore();return {w,h,p,pw,ph,start,end,lo,hi,nearest,x,timeMode,t0,t1}}
function draw(){const empty=!rows.length&&!liveQuotePreview();$('empty').hidden=!empty;if(empty){setup(canvas);$('cursorInfo').textContent='';metrics=null;for(const c of $('panes').querySelectorAll('canvas'))setup(c);return}const overlay=[];for(const k of selectedPresets()){const p=presets[k];if(!p.pane)p.specs.forEach(([name],i)=>{if(values[name])overlay.push({data:values[name],color:p.colors[i]})})}metrics=drawPlot(canvas,{main:true,bars:kind!=='observations'&&['candle','heikin'].includes($('chartType').value),series:overlay});if(!crosshair)$('cursorInfo').textContent='';for(const c of $('panes').querySelectorAll('canvas')){const k=c.dataset.preset,p=presets[k];if(!p)continue;const ss=p.specs.flatMap(([n],i)=>values[n]?[{data:values[n],color:p.colors[i]}]:[]);const pm=drawPlot(c,{series:ss,volume:!!p.volume,baseline:k==='rsi14'?50:k==='macd'?0:null,paneKey:k});paneMetrics.set(k,pm);if(pm&&rows.length){const f=paneCursors.get(k)??1,i=pm.nearest(f),ctx=c.getContext('2d'),xx=pm.x(i);if(paneCursors.has(k)){ctx.save();ctx.strokeStyle='#a5b4c6';ctx.setLineDash([3,3]);ctx.beginPath();ctx.moveTo(xx,pm.p.t);ctx.lineTo(xx,pm.h-pm.p.b);ctx.stroke();ctx.restore()}const out=c.parentElement.querySelector('.pane-readout');const vals=p.volume?['Volume '+formatMarketNumber(Number(rows[i].volume),currentSource(),{maximumFractionDigits:4})+' '+volumeUnit]:p.specs.map(([name])=>name+' '+(Number.isFinite(values[name]?.[i])?formatMarketNumber(Number(values[name][i]),currentSource(),{maximumFractionDigits:6}):'—'));if(out)out.textContent=dateLabel(rows[i].time,true)+' · '+vals.join(' · ')}}}
function heikinRows(data){let previous=null;return data.map(r=>{const close=(r.open+r.high+r.low+r.close)/4,open=previous?(previous.open+previous.close)/2:(r.open+r.close)/2;return previous={...r,open,close,high:Math.max(r.high,open,close),low:Math.min(r.low,open,close)}})}
let frame=0;function redraw(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;draw();saveChartView()})}
window.addEventListener('pagehide',saveChartView);document.addEventListener('visibilitychange',()=>{if(document.hidden)saveChartView()});
function zoomX(f,anchor=1){if(!rows.length)return;const old=view.count,n=clamp(old*f,Math.min(5,rows.length),rows.length),a=clamp(anchor,0,1),point=view.right-old*(1-a);view.count=n;view.right=clamp(point+n*(1-a),n,rows.length);crosshair=null;redraw()}
function zoomY(f,anchor=.5){if(!rows.length||!metrics)return;const old=view.span,span=clamp(old*f,Math.max(Math.abs(view.center)*1e-10,1e-10),Math.max(old,Math.abs(view.center),1)*1e6),a=clamp(anchor,0,1),price=view.center+old*(.5-a);view.center=price-span*(.5-a);view.span=span;view.autoY=false;crosshair=null;redraw()}
$('xin').onclick=()=>zoomX(.75);$('xout').onclick=()=>zoomX(1.33);$('yin').onclick=()=>zoomY(.75);$('yout').onclick=()=>zoomY(1.33);$('fitY').onclick=()=>{view.autoY=true;redraw()};$('auto').onclick=()=>{resetView();paneViews.clear();crosshair=null;redraw()};$('chartType').onchange=()=>{store('chartType',$('chartType').value);refreshLabel();redraw()};

canvas.addEventListener('contextmenu',e=>e.preventDefault());

const pointers=new Map();let drag=null;
function point(e){const r=canvas.getBoundingClientRect();return {x:e.clientX-r.left,y:e.clientY-r.top}}
function modeFor(p){if(!metrics)return 'pan';if(p.x>=metrics.w-metrics.p.r)return 'y';if(p.y>=metrics.h-metrics.p.b)return 'x';return 'pan'}
function dist(a,b){return Math.hypot(a.x-b.x,a.y-b.y)}
canvas.addEventListener('pointerdown',e=>{if(!metrics||(e.pointerType==='mouse'&&e.button!==0)||(e.pointerType==='pen'&&e.button>0))return;e.preventDefault();const p=point(e);pointers.set(e.pointerId,p);canvas.setPointerCapture(e.pointerId);if(pointers.size===2){const [a,b]=pointers.values();drag={mode:'pinch',distance:Math.max(8,dist(a,b)),anchor:clamp(((a.x+b.x)/2-metrics.p.l)/metrics.pw,0,1)}}else if(pointers.size===1){drag={mode:modeFor(p),last:p};crosshair=null}});
canvas.addEventListener('pointermove',e=>{if(!metrics)return;const p=point(e);if(!pointers.has(e.pointerId)){if(e.pointerType==='mouse'){const mode=modeFor(p);canvas.style.cursor=mode==='x'?'ew-resize':mode==='y'?'ns-resize':'crosshair';crosshair=mode==='pan'?p:null;redraw()}return}pointers.set(e.pointerId,p);if(!drag)return;if(drag.mode==='pinch'&&pointers.size>=2){const [a,b]=pointers.values(),d=Math.max(8,dist(a,b));zoomX(drag.distance/d,drag.anchor);drag.distance=d;return}const dx=p.x-drag.last.x,dy=p.y-drag.last.y;drag.last=p;if(drag.mode==='x')zoomX(Math.exp(clamp(-dx/150,-1,1)),1);else if(drag.mode==='y')zoomY(Math.exp(clamp(dy/120,-1,1)),.5);else{view.right=clamp(view.right-dx/metrics.pw*view.count,view.count,rows.length);if(Math.abs(dy)>.3){view.autoY=false;view.center+=dy/metrics.ph*view.span}crosshair=null;redraw()}});
function release(e){pointers.delete(e.pointerId);if(pointers.size===1){drag={mode:'pan',last:[...pointers.values()][0]}}else drag=null}
canvas.addEventListener('pointerup',release);canvas.addEventListener('pointercancel',release);canvas.addEventListener('lostpointercapture',release);canvas.addEventListener('pointerleave',()=>{if(!pointers.size){crosshair=null;redraw()}});
canvas.addEventListener('wheel',e=>{if(!metrics)return;e.preventDefault();const p=point(e),f=Math.exp(clamp(e.deltaY*.002,-.5,.5));if(modeFor(p)==='y'||e.shiftKey)zoomY(f,clamp((p.y-metrics.p.t)/metrics.ph,0,1));else zoomX(f,clamp((p.x-metrics.p.l)/metrics.pw,0,1))},{passive:false});
function item(label,onRemove,onOpen){const d=document.createElement('div');d.className='item';const t=document.createElement(onOpen?'button':'span');if(onOpen){t.className='open';t.onclick=onOpen}t.textContent=label;const x=document.createElement('button');x.className='remove';x.textContent='×';x.setAttribute('aria-label','Remove '+label);x.onclick=onRemove;d.append(t,x);return d}
function renderWatch(){const list=$('watchlist');list.replaceChildren();watch.forEach((m,i)=>list.append(item(m.label+' · '+m.source,()=>{watch.splice(i,1);store('watch',watch);renderWatch()},()=>{saveChartView();if(m.source!==profileSource){switchProfile(m.source);viewContext=null;rows=[];values={};quote=null;quotePreview=null;crosshair=null}clearTimeout(searchTimer);++searchId;setupSource(m.source,m.interval);selected={source:m.source,id:m.id,label:m.label,condition:m.condition||'',market_url:m.market_url,end_date:m.end_date};rememberMarket(selected,$('interval').value);$('query').value=m.source==='polymarket'?'':m.label;loadMarket(true)})))}
$('saveWatch').onclick=()=>{if(!selected||!rows.length)return status('Load a market first.',true);const m={...selected,interval:$('interval').value};if(watch.some(x=>x.source===m.source&&x.id===m.id))return status('Already saved.');watch.push(m);store('watch',watch);renderWatch();status('Market saved.')};
function indicatorSpecs(list=active,defs=presets){return list.filter(k=>defs[k]&&!(needsVolume(defs[k])&&!hasVolume())).flatMap(k=>defs[k].specs.map(([name,expr])=>({name,expr})))}
function updatePresetMenu(){const q=$('indicatorSearch').value.toLowerCase().trim(),groups={};let count=0;for(const [k,p] of Object.entries(presets)){if(!isCatalogPreset(k)||!isAvailable(k)||active.includes(k)||!p.label.toLowerCase().includes(q))continue;const category=k.startsWith('custom_')?'Custom':needsVolume(p)?'Volume':p.pane?'Momentum / volatility':'Trend / overlays';(groups[category]??=[]).push([k,p]);count++}const select=$('preset'),placeholder=new Option(count?'Choose indicator…':'No matching available indicators','');placeholder.disabled=true;select.replaceChildren(placeholder);for(const [category,items] of Object.entries(groups)){const group=document.createElement('optgroup');group.label=category;for(const [k,p] of items)group.append(new Option(p.label,k));select.append(group)}select.value='';select.disabled=!count;}
$('indicatorSearch').addEventListener('input',updatePresetMenu);
function moveIndicator(k,delta){const i=active.indexOf(k),j=i+delta;if(i<0||j<0||j>=active.length)return;[active[i],active[j]]=[active[j],active[i]];store('indicators',active);renderIndicators();refreshIndicators();redraw()}
function removeIndicator(k){active=active.filter(x=>x!==k);paneViews.delete(k);paneCursors.delete(k);store('indicators',active);if(editKey===k)closeEditor();updatePresetMenu();renderIndicators();refreshIndicators();redraw()}
function renderIndicators(){const list=$('indicatorList');list.replaceChildren();for(const k of selectedPresets()){const p=presets[k];if(!p)continue;const d=item(p.label,()=>removeIndicator(k));const b=document.createElement('button');b.className='setting';b.textContent='⚙';b.setAttribute('aria-label','Settings '+p.label);b.onclick=()=>openEditor(k);if(!p.volume)d.insertBefore(b,d.lastChild);list.append(d)}$('panes').replaceChildren();paneMetrics.clear();for(const k of selectedPresets()){const p=presets[k];if(!p.pane)continue;const pane=document.createElement('div');pane.className='pane';pane.dataset.indicator=k;const title=document.createElement('div');title.className='muted';title.textContent=p.label+(p.volume&&volumeUnit?' · '+volumeUnit:k==='turnover'&&turnoverUnit?' · '+turnoverUnit:k==='cvd'&&volumeUnit?' · '+volumeUnit:'');const header=document.createElement('div');header.className='panehead';const grip=document.createElement('span');grip.className='grip';grip.textContent='⠿';grip.title='Drag to reorder indicators';header.append(grip,title);for(const [label,fn] of [['↑',()=>moveIndicator(k,-1)],['↓',()=>moveIndicator(k,1)],['⚙',()=>openEditor(k)],['Auto Y',()=>{paneViews.delete(k);redraw()}]]){const b=document.createElement('button');b.textContent=label;b.onclick=fn;header.append(b)}const c=document.createElement('canvas');c.dataset.preset=k;c.style.height=paneHeight(k)+'px';c.setAttribute('aria-label',p.label+' chart; free horizontal and vertical pan');const readout=document.createElement('div');readout.className='pane-readout muted';readout.setAttribute('aria-live','off');const size=document.createElement('div');size.className='pane-size';const sizeLabel=document.createElement('span');sizeLabel.textContent='Height';size.append(sizeLabel);for(const [label,fn] of [['−',()=>resizePane(c,k,paneHeight(k)-40)],['+',()=>resizePane(c,k,paneHeight(k)+40)],['Y −',()=>scalePane(k,1.33)],['Y +',()=>scalePane(k,.75)]]){const b=document.createElement('button');b.textContent=label;b.onclick=fn;size.append(b)}const resize=document.createElement('div');resize.className='pane-resize';resize.title='Drag to change indicator height';resize.setAttribute('role','separator');resize.setAttribute('aria-label','Resize indicator height');let start=null;resize.addEventListener('pointerdown',e=>{if(e.button>0)return;e.preventDefault();start={y:e.clientY,h:paneHeight(k)};resize.setPointerCapture(e.pointerId)});resize.addEventListener('pointermove',e=>{if(start&&resize.hasPointerCapture(e.pointerId))resizePane(c,k,start.h+e.clientY-start.y,false)});const end=()=>{if(start){start=null;store('paneHeights',paneHeights)}};for(const ev of ['pointerup','pointercancel','lostpointercapture'])resize.addEventListener(ev,end);pane.append(header,c,readout,size,resize);$('panes').append(pane);wirePane(c,k);wireIndicatorDrag(grip,k)}}
function scanGroups(defs=presets,list=active){return Object.entries(defs).filter(([k,p])=>(isCatalogPreset(k)||list.includes(k))&&p.specs.length&&!(needsVolume(p)&&!hasVolume())).slice(0,64).map(([key,p])=>({key,specs:p.specs.map(([name,expr])=>({name,expr})),active:list.includes(key)}))}
async function refreshIndicators(){const gen=++indId,data=rows;indicatorError='';indicatorUpdatedAt=0;refreshLabel();if(data.length<2){values={};setAvailability([],true);redraw();return}try{const result=await api('/api/indicator-scan',{rows:data,groups:scanGroups(),kind,interval:$('interval').value});if(gen===indId&&data===rows){values=result.indicators||{};setAvailability(Array.isArray(result.available)?result.available:[],true);indicatorUpdatedAt=Date.now()/1000;refreshLabel();redraw()}}catch(err){if(gen===indId&&data===rows){values={};setAvailability([],false);indicatorError=err.message;refreshLabel();redraw()}}}
$('preset').onchange=()=>{const k=$('preset').value;$('preset').value='';if(!isCatalogPreset(k)||!presets[k]||!isAvailable(k)||active.includes(k))return;if(needsVolume(presets[k])&&!hasVolume())return status('This indicator requires complete trading volume for the current market.',true);if(indicatorSpecs([...active.filter(isAvailable),k]).length>20)return status('MVP limit: 20 indicator series.',true);active.push(k);store('indicators',active);$('indicatorSearch').value='';updatePresetMenu();renderIndicators();refreshIndicators();redraw()};
function closeEditor(){editKey=null;$('editor').hidden=true;$('editor').replaceChildren()}
function openEditor(k=null){editKey=k||'new';const existing=k?presets[k]:{label:'My indicator',specs:[['custom_'+Date.now().toString(36),'sma(close, 20)']],colors:['#e8c16d'],pane:false};if(!existing)return;const p=JSON.parse(JSON.stringify(existing)),ed=$('editor');ed.replaceChildren();ed.hidden=false;const form=document.createElement('form');const heading=document.createElement('h2');heading.textContent=k?'Indicator settings':'Create indicator';form.append(heading);function field(label,value,type='text'){const l=document.createElement('label');l.textContent=label;const i=document.createElement('input');i.type=type;i.value=value;l.append(i);form.append(l);return i}const name=field('Name',p.label);name.maxLength=60;const expressions=p.specs.map(([n,e],i)=>{const formula=field(p.specs.length===1?'Formula':n+' formula',e);formula.maxLength=500;const color=field('Line color',p.colors[i]||'#e8c16d','color');return {n,formula,color}});const pl=document.createElement('label');pl.textContent='Placement';const placement=document.createElement('select');placement.add(new Option('On price chart','overlay'));placement.add(new Option('Separate chart','pane'));placement.value=p.pane?'pane':'overlay';placement.disabled=!!p.volume;pl.append(placement);form.append(pl);if(expressions.length){const help=document.createElement('div');help.className='muted';help.textContent='Change periods directly in the formula, e.g. ema(close, 50). Functions: sma, ema, wma, rsi, std, atr, roc, highest, lowest, lag, cci, adx, obv, mfi, vwap. Use open, high, low, close, volume, turnover, delta (when available), cvd(). Formulas use restricted math, not Python or Pine.';form.append(help)}const msg=document.createElement('div');msg.className='muted';form.append(msg);const buttons=document.createElement('div');buttons.className='buttons';const save=document.createElement('button');save.className='primary';save.type='submit';save.textContent='Save';const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';cancel.onclick=closeEditor;buttons.append(save,cancel);if(k&&Object.hasOwn(originalPresets,k)){const reset=document.createElement('button');reset.type='button';reset.textContent='Reset defaults';reset.onclick=()=>{const p=originalPresets[k];name.value=p.label;placement.value=p.pane?'pane':'overlay';expressions.forEach((v,i)=>{v.formula.value=p.specs[i][1];v.color.value=p.colors[i]})};buttons.append(reset)}form.append(buttons);ed.append(form);form.onsubmit=async e=>{e.preventDefault();const label=name.value.trim();if(!label){msg.textContent='Enter a name.';return}const key=k||p.specs[0][0];const proposed={...p,label,specs:expressions.map(v=>[v.n,v.formula.value.trim()]),colors:expressions.map(v=>v.color.value),pane:p.volume||placement.value==='pane'};const next=[...active];if(!next.includes(key))next.push(key);const defs={...presets,[key]:proposed},specs=indicatorSpecs(next.filter(k=>k===key||isAvailable(k)),defs);if(specs.length>20){msg.textContent='MVP limit: 20 indicator series.';return}if(rows.length<2){msg.textContent='Load a market with at least two historical prices first.';return}save.disabled=true;msg.textContent='Validating…';const editorSource=profileSource,editorMarket=selected?.id,editorInterval=$('interval').value;try{const check=await api('/api/indicator-scan',{rows,groups:scanGroups(defs,next),kind,interval:$('interval').value});if(editorSource!==profileSource||editorMarket!==selected?.id||editorInterval!==$('interval').value||editKey!==(k||'new'))return;if(!check.available?.includes(key))throw Error('Formula cannot be calculated from the current market data. Check inputs and history length.');presets[key]=proposed;savedPresets[key]=proposed;store('customPresets',savedPresets);active=next;store('indicators',active);paneViews.delete(key);closeEditor();setAvailability([...availableIndicators,key],true);updatePresetMenu();renderIndicators();refreshIndicators();redraw()}catch(err){msg.textContent=err.message;save.disabled=false}}}
$('newCustom').onclick=()=>openEditor();
function wirePane(c,k){const ps=new Map();let d=null;function loc(e){const r=c.getBoundingClientRect();return{x:e.clientX-r.left,y:e.clientY-r.top}}function mode(p,m){return p.x>=m.w-m.p.r?'y':p.y>=m.h-m.p.b?'x':'pan'}
function cursor(p,m){paneCursors.set(k,clamp((p.x-m.p.l)/m.pw,0,1));redraw()}
c.addEventListener('pointerdown',e=>{const m=paneMetrics.get(k);if(!m||e.button>0)return;e.preventDefault();const p=loc(e);ps.set(e.pointerId,p);c.setPointerCapture(e.pointerId);if(ps.size===2){const [a,b]=ps.values();d={mode:'pinch',distance:Math.max(8,dist(a,b)),anchor:clamp(((a.x+b.x)/2-m.p.l)/m.pw,0,1)}}else if(ps.size===1){d={mode:mode(p,m),last:p};cursor(p,m)}});
c.addEventListener('pointermove',e=>{const m=paneMetrics.get(k),v=paneViews.get(k);if(!m||!v)return;const p=loc(e);if(!ps.has(e.pointerId)){if(e.pointerType==='mouse')cursor(p,m);return}if(!d)return;ps.set(e.pointerId,p);if(d.mode==='pinch'&&ps.size>=2){const[a,b]=ps.values(),n=Math.max(8,dist(a,b));zoomX(d.distance/n,d.anchor);d.distance=n;return}const dx=p.x-d.last.x,dy=p.y-d.last.y;d.last=p;if(d.mode==='x')zoomX(Math.exp(clamp(-dx/150,-1,1)));else if(d.mode==='y')scalePane(k,Math.exp(clamp(dy/120,-1,1)));else{view.right=clamp(view.right-dx/m.pw*view.count,view.count,rows.length);if(Math.abs(dy)>.3){v.autoY=false;v.center+=dy/m.ph*v.span}crosshair=null;cursor(p,m)}});
function release(e){ps.delete(e.pointerId);d=ps.size===1?{mode:'pan',last:[...ps.values()][0]}:null}
for(const type of ['pointerup','pointercancel','lostpointercapture'])c.addEventListener(type,release);
c.addEventListener('wheel',e=>{const m=paneMetrics.get(k);if(!m)return;e.preventDefault();const p=loc(e),f=Math.exp(clamp(e.deltaY*.002,-.5,.5));if(mode(p,m)==='y'||e.shiftKey)scalePane(k,f);else zoomX(f,clamp((p.x-m.p.l)/m.pw,0,1))},{passive:false})}
function wireIndicatorDrag(handle,k){let target=null;handle.addEventListener('pointerdown',e=>{if(e.button>0)return;e.preventDefault();handle.setPointerCapture(e.pointerId);handle.closest('.pane').classList.add('dragging')});handle.addEventListener('pointermove',e=>{if(!handle.hasPointerCapture(e.pointerId))return;const el=document.elementFromPoint(e.clientX,e.clientY)?.closest('.pane');if(target)target.classList.remove('target');target=el&&el.dataset.indicator!==k?el:null;if(target)target.classList.add('target')});const end=e=>{const own=handle.closest('.pane');if(own)own.classList.remove('dragging');if(target){const other=target.dataset.indicator;target.classList.remove('target');target=null;if(e.type==='pointerup'){const i=active.indexOf(k),j=active.indexOf(other);if(i>=0&&j>=0){active.splice(i,1);active.splice(j,0,k);store('indicators',active);renderIndicators();refreshIndicators();redraw()}}}};for(const type of ['pointerup','pointercancel','lostpointercapture'])handle.addEventListener(type,end)}
function renderTimeframes(){
const menu=$('tfMenu'),select=$('interval'),value=select.value;
$('tfToggle').textContent=(select.selectedOptions[0]?.text||'1h')+' ▾';
menu.replaceChildren();
const groups=[['Minutes',standardIntervals.filter(([n])=>typeof n==='number'&&n<60)],['Hours',standardIntervals.filter(([n])=>typeof n==='number'&&n>=60)],['Days, weeks & months',standardIntervals.filter(([n])=>typeof n==='string')]];
for(const [label,items] of groups){const g=document.createElement('div');g.className='tfgroup';const title=document.createElement('span');title.className='muted';title.textContent=label;const bgroup=document.createElement('div');bgroup.className='tfbuttons';for(const [v,l] of items){const b=document.createElement('button');b.type='button';b.textContent=l;b.classList.toggle('active',String(v)===value);b.onclick=()=>{select.value=String(v);select.onchange();menu.hidden=true;$('tfToggle').setAttribute('aria-expanded','false')};bgroup.append(b)}g.append(title,bgroup);menu.append(g)}
const extras=[...select.options].filter(o=>o.value!=='custom'&&!standardIntervals.some(([n])=>String(n)===o.value));const g=document.createElement('div');g.className='tfgroup';const title=document.createElement('span');title.className='muted';title.textContent='Custom';const bg=document.createElement('div');bg.className='tfbuttons';for(const o of extras){const b=document.createElement('button');b.textContent=o.text;b.classList.toggle('active',o.value===value);b.onclick=()=>{select.value=o.value;select.onchange();menu.hidden=true;$('tfToggle').setAttribute('aria-expanded','false')};bg.append(b)}const add=document.createElement('button');add.textContent='+ Custom interval';add.onclick=()=>{select.value='custom';select.onchange();menu.hidden=true;$('tfToggle').setAttribute('aria-expanded','false')};bg.append(add);g.append(title,bg);menu.append(g)}
$('tfToggle').onclick=()=>{$('query').blur();$('tfMenu').hidden=!$('tfMenu').hidden;$('tfToggle').setAttribute('aria-expanded',String(!$('tfMenu').hidden))};
document.addEventListener('pointerdown',e=>{if(!e.target.closest('.tfwrap')){$('tfMenu').hidden=true;$('tfToggle').setAttribute('aria-expanded','false')}});
function keyboardViewport(){const vv=window.visualViewport,h=vv?.height||innerHeight;const focused=document.activeElement?.matches('input:not([type=color]),textarea');const opened=focused&&(innerHeight-h>100||h<450);document.body.classList.toggle('keyboard-open',!!opened);document.documentElement.style.setProperty('--keyboard-results',Math.max(90,Math.min(240,h*.36))+'px');if(opened&&document.activeElement===$('query'))$('query').scrollIntoView({block:'nearest',inline:'nearest'})}
window.visualViewport?.addEventListener('resize',keyboardViewport);document.addEventListener('focusin',()=>setTimeout(keyboardViewport,100));document.addEventListener('focusout',()=>setTimeout(keyboardViewport,100));keyboardViewport();
const defaults=['market','chart','watch','indicators'];
let extraIds=[],chartOrder=['main'];
function panels(){return [...workspace.children].filter(x=>x.classList.contains('panel'))}
function normalizedChartOrder(stored,ids){const allowed=['main',...ids],raw=Array.isArray(stored)?stored:[];return [...new Set([...raw.map(k=>k==='market'?'main':k).filter(k=>allowed.includes(k)),...allowed])]}
function saveChartOrder(){store('extraCharts',extraIds);store('layout',chartOrder)}
function orderButtons(id,container){container.replaceChildren();for(const [label,step,description] of [['↑',-1,'Move chart up'],['↓',1,'Move chart down']]){const b=document.createElement('button');b.type='button';b.textContent=label;b.title=description;b.setAttribute('aria-label',description);b.disabled=chartOrder.indexOf(id)+step<0||chartOrder.indexOf(id)+step>=chartOrder.length;b.onclick=()=>moveChart(id,step);container.append(b)}}
function applyChartOrder(){if(embedded)return;const all=panels();chartOrder.forEach((id,index)=>{if(id==='main'){defaults.forEach((k,i)=>{const p=all.find(x=>x.dataset.block===k);if(p)p.style.order=String(index*4+i)});const buttons=$('mainChartOrder');buttons.hidden=chartOrder.length<2;orderButtons(id,buttons)}else{const p=all.find(x=>x.dataset.block===id);if(p){p.style.order=String(index*4);orderButtons(id,p.querySelector('.chart-order'))}}});redraw()}
function moveChart(id,step){const i=chartOrder.indexOf(id),next=i+step;if(i<0||next<0||next>=chartOrder.length)return;[chartOrder[i],chartOrder[next]]=[chartOrder[next],chartOrder[i]];saveChartOrder();applyChartOrder();const p=panels().find(x=>x.dataset.block===(id==='main'?'market':id));p?.scrollIntoView({block:'start'})}
function restoreSourceLayout(){
 if(embedded)return;
 for(const p of panels())if(p.classList.contains('extra-chart'))p.remove();
 workspace.classList.remove('floating');workspace.style.height='';
 const stored=read('extraCharts',[]);extraIds=Array.isArray(stored)?[...new Set(stored.filter(k=>/^c[a-z0-9]{1,24}$/.test(k)))].slice(0,3):[];
 chartOrder=normalizedChartOrder(read('layout',[]),extraIds);
 for(const id of extraIds)makeExtra(id);
 store('floating',false);saveChartOrder();applyChartOrder();
}
function makeExtra(id){const p=document.createElement('section');p.className='panel extra-chart';p.dataset.block=id;const head=document.createElement('div');head.className='heading';const title=document.createElement('h2');title.textContent='Chart window';const buttons=document.createElement('div');buttons.className='chart-order';const close=document.createElement('button');close.type='button';close.textContent='×';close.title='Close chart';close.onclick=()=>{extraIds=extraIds.filter(x=>x!==id);chartOrder=chartOrder.filter(x=>x!==id);p.remove();saveChartOrder();applyChartOrder()};head.append(title,buttons,close);const iframe=document.createElement('iframe');iframe.src='/?chart='+encodeURIComponent(id);iframe.title='Independent market chart';iframe.loading='eager';p.append(head,iframe);workspace.append(p);return p}
if(!embedded){restoreSourceLayout();$('addChart').onclick=()=>{if(extraIds.length>=3)return status('Up to four chart windows on the free server.',true);const id='c'+Date.now().toString(36)+Math.random().toString(36).slice(2,7);if(selected)try{localStorage.setItem('ml6-'+id+'-currentMarket',JSON.stringify({...selected,interval:$('interval').value}));localStorage.setItem('ml6-'+id+'-currentSource',JSON.stringify(selected.source));sharedWrite('ml6-'+id+'-currentMarket',{...selected,interval:$('interval').value});sharedWrite('ml6-'+id+'-currentSource',selected.source)}catch{}extraIds.push(id);chartOrder.push(id);const p=makeExtra(id);saveChartOrder();applyChartOrder();p.scrollIntoView({block:'start'})}}
window.addEventListener('resize',redraw);if('ResizeObserver'in window)new ResizeObserver(redraw).observe(canvas);

const savedType=read('chartType','candle');if([...$('chartType').options].some(o=>o.value===savedType))$('chartType').value=savedType;const storedSource=read('currentSource',legacyMarket?.source||'kraken');const initialSource=Object.hasOwn(sourceConfig,storedSource)?storedSource:'kraken';resetView();updatePresetMenu();renderWatch();openSource(initialSource);


let remoteSyncBusy=false;
async function syncRemoteSettings(){
 if(document.hidden||embedded||remoteSyncBusy||sharedBusy||Object.keys(sharedPending).length)return;
 remoteSyncBusy=true;
 try{
  const response=await fetch('/api/shared-settings',{cache:'no-store'});
  if(!response.ok)return;
  const {settings}=await response.json();
  if(sharedBusy||Object.keys(sharedPending).length)return;
  const changed=[];
  for(const [k,v] of Object.entries(settings)){
   if(!sharedKey.test(k))continue;
   const value=JSON.stringify(v);
   if(localStorage.getItem(k)!==value){localStorage.setItem(k,value);changed.push(k)}
  }
  if(changed.includes(prefix+'discovery-v2-'+discoverySource)){loadDiscoverySettings(discoverySource);renderDiscoverySettings();updateDiscoveryButtons()}
  if(changed.includes(prefix+'automationSearchQuery')&&discoverySource==='polymarket'&&document.activeElement!==$('query'))$('query').value=rawRead('automationSearchQuery','');
  if(changed.includes(prefix+'resultSortPreferences')){
   const p=rawRead('resultSortPreferences',{});if(['volume24h','end'].includes(p.key))$('resultSortKey').value=p.key;else $('resultSortKey').value='volume24h';
   const c=resultSortContext;if(c&&c.gen===searchId)showDiscoveryEvents(...c.args);
  }
 }catch(e){}finally{remoteSyncBusy=false}
}
setInterval(syncRemoteSettings,3000);
document.addEventListener('visibilitychange',syncRemoteSettings);

}
initializeMarketLab().catch(e=>console.error('MarketLab initialization failed',e));

