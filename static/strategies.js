'use strict';
// A separate read-only strategy workspace; existing chart settings remain untouched.
(()=>{
const el=id=>document.getElementById(id);
const fields=['flowExpiry','flowVolume','flowWindow','flowBaseline','flowLevels','flowObi','flowRvol','flowPriceChange','flowMaxSpread','flowCvdCandles','flowMinTrades','flowMaxTradeShare'];
const settingsKey='marketlab-breakout-v1-settings',samplesKey='marketlab-breakout-v1-samples';
function getLocal(key,def){try{return JSON.parse(localStorage.getItem(key))??def}catch{return def}}
function putLocal(key,value){localStorage.setItem(key,JSON.stringify(value))}
const old=getLocal(settingsKey,{});
for(const k of fields)if(old&&Object.hasOwn(old,k))el(k).value=String(old[k]);
function settings(){
 const n=(id,min,max,integer=false)=>{const v=Number(el(id).value);if(!el(id).value||!Number.isFinite(v)||v<min||v>max||(integer&&!Number.isInteger(v)))throw Error('Check '+el(id).parentElement.firstChild.textContent);return v};
 const p={expiryHours:n('flowExpiry',1,720,true),volumeMin:n('flowVolume',0,1e12),window:n('flowWindow',60,1800,true),baselinePeriod:n('flowBaseline',1,100,true),cvdCandles:n('flowCvdCandles',1,100,true),minTrades:n('flowMinTrades',1,10000,true),maxTradeShare:n('flowMaxTradeShare',0.1,100)/100,levels:n('flowLevels',1,20,true),cvd:0,obi:2*n('flowObi',0,100)/100-1,rvol:n('flowRvol',0.1,100),priceChange:n('flowPriceChange',0.1,100)/100,maxSpread:n('flowMaxSpread',0.1,100)/100,direction:'buy',qty:10,fee:0};
 if(![60,300,900,1800].includes(p.window))throw Error('Unsupported timeframe');
 try{putLocal(settingsKey,Object.fromEntries(fields.map(k=>[k,el(k).value])))}catch{}
 return p
}
for(const k of fields)el(k).addEventListener('change',()=>{try{settings()}catch(e){show(e.message,true)}});
function show(s,error=false){el('strategyStatus').textContent=s;el('strategyStatus').classList.toggle('error',error)}
const signed=v=>Number.isFinite(v)?(v>0?'+':'')+(v*100).toFixed(1)+'%':'—';
const pct=v=>(v*100).toFixed(2)+'%';
const shares=v=>Number(v).toLocaleString('en-US',{maximumFractionDigits:2});
const money=v=>Number(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})+' USDC';
function match(row,p,direction=p.direction){
 if(direction==='sell'||!row||![row.rvol,row.price_change,row.obi,row.spread,row.bid_depth,row.ask_depth,row.trades,row.max_trade_share].every(Number.isFinite))return null;
 if(!Array.isArray(row.cvd_deltas)||row.cvd_deltas.length!==p.cvdCandles||!row.cvd_deltas.every(v=>Number.isFinite(v)&&v>0))return null;
 const eps=1e-9;
 if(row.trades<p.minTrades||row.max_trade_share>p.maxTradeShare+eps||row.spread<=0||Math.min(row.bid_depth,row.ask_depth)<=0)return null;
 if(row.rvol+eps<p.rvol||row.price_change+eps<p.priceChange||row.obi+eps<p.obi||row.spread>p.maxSpread+eps)return null;
 return {side:'Buy pressure'}
}
function sampleKey(r,p){return JSON.stringify([r.id,p.window,p.levels,p.baselinePeriod,p.cvdCandles])}
function saveSamples(rows,p,label){
 let all=getLocal(samplesKey,{});if(!all||typeof all!=='object'||Array.isArray(all))all={};
 for(const r of rows){
   const key=sampleKey(r,p),previous=all[key];
   const list=Array.isArray(previous?.samples)?previous.samples:[];
   const sample={time:r.time,book_time:r.book_time,trade_end:r.trade_end,bid:r.bid,ask:r.ask,bid_size:r.bid_size,ask_size:r.ask_size,bid_depth:r.bid_depth,ask_depth:r.ask_depth,spread:r.spread,obi:r.obi,cvd_ratio:r.cvd_ratio,cvd:r.cvd,trades:r.trades,rvol:r.rvol,price_change:r.price_change,cvd_deltas:r.cvd_deltas,max_trade_share:r.max_trade_share};
   if(!Number.isFinite(sample.time)||!Number.isFinite(sample.bid)||!Number.isFinite(sample.ask)||!Number.isFinite(sample.book_time))continue;
   if(!list.some(x=>x.time===sample.time)){list.push(sample);list.sort((a,b)=>a.time-b.time)}
   delete all[key];all[key]={label:label||previous?.label||r.label,id:r.id,condition:r.condition,window:p.window,levels:p.levels,baselinePeriod:p.baselinePeriod,cvdCandles:p.cvdCandles,samples:list.slice(-300)};
 }
 for(const k of Object.keys(all).slice(0,Math.max(0,Object.keys(all).length-24)))delete all[k];
 try{putLocal(samplesKey,all);return true}catch{return false}
}
function refreshTestMarkets(){const select=el('flowTestMarket'),old=select.value,all=getLocal(samplesKey,{});select.replaceChildren();for(const [key,value] of Object.entries(all||{})){if(!Array.isArray(value.samples)||!value.samples.length)continue;select.add(new Option(value.label+' · '+(value.window/60)+'m · '+value.levels+' levels · '+value.samples.length+' snapshots',key))}if([...select.options].some(o=>o.value===old))select.value=old;el('runFlowTest').disabled=!select.options.length}
let busy=false,recordTimer=null,recordTarget=null,scanController=null;
function stopRecord(){if(recordTimer!==null)clearTimeout(recordTimer);recordTimer=null;recordTarget=null;el('recordFlow').textContent='Record selected market'}
function setBusy(on){busy=on;el('useStrategy').disabled=on&&!scanController;el('useStrategy').textContent=scanController?'Stop search':'Use strategy';el('runFlowTest').disabled=on||!el('flowTestMarket').options.length}
function openOutcome(row,p){stopRecord();cancelDrawing();saveChartView();if(profileSource!=='polymarket')openSource('polymarket');clearTimeout(searchTimer);++searchId;selected={source:'polymarket',id:String(row.id),condition:String(row.condition),label:String(row.label),market_url:row.market_url};rememberMarket(selected,el('interval').value);el('query').value=selected.label;el('results').hidden=true;loadMarket(true);if(p){activateFlow(p);seedFlow(row,p)}el('chart').scrollIntoView({block:'nearest'})}
function endSort(a,b){const x=Number.isFinite(a.end_time)?a.end_time:Infinity,y=Number.isFinite(b.end_time)?b.end_time:Infinity;if(x!==y)return x<y?-1:1;return String(a.id).localeCompare(String(b.id))}
function endLabel(row){if(!Number.isFinite(row.end_time))return 'End date unavailable';const raw=String(row.end_date||'');if(/^\d{4}-\d{2}-\d{2}$/.test(raw))return 'Ends '+raw+' (date only)';return 'Ends '+new Date(row.end_time*1000).toLocaleString()}
// Search results are immutable observations. Only subsequent pages are requested.
const FLOW_REFRESH_MS=5000;
let snapshotRows=new Map(),snapshotParams=null;
function snapshotPrice(row){
 if(Number.isFinite(row.price)&&row.price>=0&&row.price<=1)return {value:row.price,type:'Polymarket outcome price (Gamma snapshot at discovery)'};
 return null
}
function appendSnapshots(target,rows,p,now=Date.now()/1000){
 for(const row of rows){
   const id=String(row.id);
   if(target.has(id)||!Number.isFinite(row.end_time)||row.end_time<=now||row.end_time>now+p.expiryHours*3600)continue;
   const signal=match(row,p);
   if(signal)target.set(id,{...row,signal});
 }
 return target.size
}
function drawSnapshots(){
 const out=el('strategyResults');out.replaceChildren();if(!snapshotParams)return;
 const ranked=[...snapshotRows.values()].sort(endSort);
 for(const row of ranked){
   const block=document.createElement('div');block.className='strategy-result';block.dataset.outcome=String(row.id);
   const body=document.createElement('div'),heading=document.createElement('div');heading.className='strategy-result-heading';
   const title=document.createElement('strong');title.textContent=row.label;
   const price=document.createElement('strong');price.className='strategy-result-price';
   const quote=snapshotPrice(row);price.textContent=quote?pct(quote.value):'—';price.title=quote?quote.type:'Price unavailable';
   heading.append(title,price);
   const expiry=document.createElement('div');expiry.className='muted';expiry.textContent=endLabel(row);
   const line=document.createElement('div');line.className=row.signal.side==='Buy pressure'?'strategy-buy':'strategy-sell';line.textContent=row.signal.side;
   const detail=document.createElement('div');detail.className='muted';
   detail.textContent='RVOL '+row.rvol.toFixed(2)+'× · Price +'+(row.price_change*100).toFixed(2)+'¢ · CVD '+row.cvd_deltas.length+'/'+row.cvd_deltas.length+' positive · Bid share '+((1+row.obi)*50).toFixed(1)+'% · Spread '+(row.spread*100).toFixed(2)+'¢ · '+row.trades+' trades · Candle end '+new Date(row.trade_end*1000).toLocaleTimeString()+' · Found '+new Date(row.time*1000).toLocaleTimeString();
   body.append(heading,expiry,line,detail);
   const actions=document.createElement('div');actions.className='strategy-result-actions';
   const open=document.createElement('button');open.textContent='Open chart';open.onclick=()=>openOutcome(row,snapshotParams);
   actions.append(open);block.append(body,actions);out.append(block)
 }
 if(!ranked.length){const msg=document.createElement('div');msg.className='muted';msg.textContent=scanController?'No verified matching outcomes so far.':'No matching outcomes found.';out.append(msg)}
 updateSnapshotStatus()
}
function updateSnapshotStatus(){el('flowWatchStatus').textContent=snapshotParams?snapshotRows.size+' results · '+(scanController?'searching next pages · saved observations':'saved observations · not live quotes'):''}
function renderResults(data,p){snapshotParams={...p};appendSnapshots(snapshotRows,data.rows,p);drawSnapshots();return snapshotRows.size}
function waitScanPage(ms,signal){
 if(ms<=0||signal.aborted)return Promise.resolve();
 return new Promise(resolve=>{let timer;const done=()=>{clearTimeout(timer);signal.removeEventListener('abort',done);resolve()};timer=setTimeout(done,ms);signal.addEventListener('abort',done,{once:true})})
}
function query(p,target){const q=new URLSearchParams({window:String(p.window),levels:String(p.levels)});if(target){q.set('token',target.id);q.set('condition',target.condition)}return '/api/strategies/order-flow?'+q}
el('strategiesToggle').onclick=()=>{el('strategiesPanel').hidden=!el('strategiesPanel').hidden;el('strategiesToggle').setAttribute('aria-expanded',String(!el('strategiesPanel').hidden))};
async function fetchScanPage(q,signal){const response=await fetch('/api/strategies/volume-breakout-page?'+q,{signal});const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Scan request failed ('+response.status+')');return data}
el('useStrategy').onclick=async()=>{
 if(scanController){scanController.abort();el('useStrategy').disabled=true;return}
 if(busy)return;
 let aggregate={rows:[],checked:0,contracts:0,skipped:0,obi_filtered:0,candidates:0,invalid_contracts:0},pages=0,p=null;
 const controller=new AbortController();scanController=controller;setBusy(true);
 function summary(prefix,n){return prefix+aggregate.contracts+' contracts / '+aggregate.checked+' outcomes · '+aggregate.candidates+' book candidates · '+n+' matching outcomes · '+aggregate.skipped+' unavailable'+(aggregate.invalid_contracts?' · '+aggregate.invalid_contracts+' invalid contracts':'')}
 try{
   p=settings();stopRecord();snapshotRows.clear();snapshotParams={...p};activateFlow(p);el('strategyResults').replaceChildren();updateSnapshotStatus();show('Searching active markets ending within '+p.expiryHours+' hours · 24h volume ≥ 
   let cursor='';const anchor=Math.floor(Date.now()/1000),seen=new Set();
   do{
     if(controller.signal.aborted)break;
     const q=new URLSearchParams({levels:String(p.levels),obi:String(p.obi),window:String(p.window),expiry_hours:String(p.expiryHours),volume_min:String(p.volumeMin),baseline_period:String(p.baselinePeriod),cvd_candles:String(p.cvdCandles),cursor,anchor:String(anchor)});
     const pageStarted=performance.now();
     const data=await fetchScanPage(q,controller.signal);
     if(controller.signal.aborted)break;
     if(!Array.isArray(data.rows))throw Error('Invalid scanner response');
     const before=new Set(snapshotRows.keys());
     const n=renderResults(data,p);
     for(const [id,row] of snapshotRows)if(!before.has(id))seedFlow(row,p);
     aggregate.rows=[...snapshotRows.values()];
     for(const k of ['checked','contracts','skipped','obi_filtered','candidates','invalid_contracts'])aggregate[k]+=Number(data[k])||0;
     aggregate.updated=data.updated;pages++;
     show(summary(data.next_cursor?'Scanning · ':'Complete · ',n));
     cursor=data.next_cursor||'';if(cursor){if(seen.has(cursor))throw Error('Repeated market cursor');seen.add(cursor);await waitScanPage(Math.max(0,FLOW_REFRESH_MS-(performance.now()-pageStarted)),controller.signal)}
   }while(cursor);
   if(!controller.signal.aborted){const saved=saveSamples([...snapshotRows.values()],p);refreshTestMarkets();show(el('strategyStatus').textContent+' · '+new Date(aggregate.updated*1000).toLocaleTimeString()+(saved?'':' · storage unavailable'))}
 }catch(e){if(!controller.signal.aborted)show((pages?'Partial scan · '+aggregate.contracts+' contracts · ':'')+e.message,true)}
 finally{
   if(controller.signal.aborted){const n=snapshotRows.size;if(p&&aggregate.rows.length){saveSamples([...snapshotRows.values()],p);refreshTestMarkets()}show(summary('Stopped · ',n))}
   scanController=null;setBusy(false);drawSnapshots();if(flowTarget())scheduleFlow(100)
 }
};
async function capture(target){if(recordTarget!==target)return;if(document.hidden){recordTimer=setTimeout(()=>capture(target),30000);return}if(selected?.source!=='polymarket'||selected?.id!==target.id){stopRecord();show('Recording stopped: selected market changed.');return}if(busy){recordTimer=setTimeout(()=>capture(target),30000);return}setBusy(true);try{const data=await api(query(target.p,target));if(recordTarget!==target)return;const saved=saveSamples(data.rows||[],target.p,target.label);refreshTestMarkets();if(!saved){stopRecord();show('Recording stopped: browser storage unavailable.',true);return}if(data.rows?.length){const row={...data.rows[0],label:target.label};renderResults({...data,rows:[row]},target.p);show('Recording '+target.label+' · '+new Date(row.time*1000).toLocaleTimeString()+' · CVD '+signed(row.cvd_ratio)+' · OBI '+signed(row.obi))}else show('Recording: data unavailable for this sample; no synthetic values saved.',true)}catch(e){show('Recording: '+e.message,true)}finally{setBusy(false);if(recordTarget===target)recordTimer=setTimeout(()=>capture(target),30000)}}
el('recordFlow').onclick=()=>{if(recordTarget){stopRecord();show('Recording stopped. Saved samples retained.');return}if(busy)return;try{if(selected?.source!=='polymarket'||!selected.condition)throw Error('Open a live Polymarket outcome first.');const p=settings();recordTarget={id:selected.id,condition:selected.condition,label:selected.label,p};el('recordFlow').textContent='Stop recording';show('Recording sampled quotes every 30 s while this tab is visible…');void capture(recordTarget)}catch(e){show(e.message,true)}};
// Long-only sample simulation. Signal at t; hypothetical execution at next sample only.
function paperTest(raw,p){
 const rows=raw.filter(x=>[x.time,x.bid,x.ask,x.bid_size,x.ask_size,x.book_time,x.trade_end].every(Number.isFinite)&&x.bid>=0&&x.ask<=1&&x.bid<x.ask&&x.bid_size>0&&x.ask_size>0).sort((a,b)=>a.time-b.time);
 if(rows.length<3)throw Error('At least three recorded snapshots are required. More samples are needed for meaningful results.');
 let qty=0,basis=0,realized=0,closed=0,wins=0,entries=0,gaps=0,skipped=0,peak=0,drawdown=0;
 for(let i=1;i<rows.length;i++){
   const prev=rows[i-1],cur=rows[i],gap=cur.time-prev.time;
   if(gap<=0||gap>120){gaps++;continue}
   const signal=match(prev,p,'buy');
   if(qty===0&&signal){if(cur.ask_size>=p.qty){qty=p.qty;basis=qty*cur.ask*(1+p.fee);entries++}else skipped++}
   else if(qty>0&&!signal){if(cur.bid_size>=qty){const gain=qty*cur.bid*(1-p.fee)-basis;realized+=gain;closed++;if(gain>0)wins++;qty=0;basis=0}else skipped++}
   const mark=realized+(qty?qty*cur.bid*(1-p.fee)-basis:0);peak=Math.max(peak,mark);drawdown=Math.max(drawdown,peak-mark)
 }
 const last=rows.at(-1),unrealized=qty?qty*last.bid*(1-p.fee)-basis:0;
 return {samples:rows.length,start:rows[0].time,end:last.time,entries,closed,wins,realized,unrealized,open:qty>0,gaps,skipped,drawdown}
}
el('testStrategy').onclick=()=>{el('strategyTestPanel').hidden=!el('strategyTestPanel').hidden;refreshTestMarkets();if(!el('flowTestMarket').options.length)el('flowTestOutput').textContent='No recorded snapshots yet. Scan or record an open Polymarket market first.'};
el('runFlowTest').onclick=()=>{try{const p=settings(),all=getLocal(samplesKey,{}),series=all[el('flowTestMarket').value];if(!series)throw Error('Choose a recorded outcome');if(series.window!==p.window||series.levels!==p.levels||series.baselinePeriod!==p.baselinePeriod||series.cvdCandles!==p.cvdCandles)throw Error('Select the recorded timeframe, book levels, RVOL lookback and CVD candle count before testing.');const result=paperTest(series.samples,p);el('flowTestOutput').textContent='Sample-based paper test · long only (buy selected outcome)\n'+new Date(result.start*1000).toLocaleString()+' — '+new Date(result.end*1000).toLocaleString()+' · '+result.samples+' snapshots\nEntries: '+result.entries+' · Closed trades: '+result.closed+' · Win rate: '+(result.closed?(result.wins/result.closed*100).toFixed(1)+'%':'—')+'\nRealized P&L: '+money(result.realized)+' · Open position mark: '+money(result.unrealized)+'\nMax observed drawdown: '+money(result.drawdown)+' · Gaps >120 s or duplicates: '+result.gaps+' · Insufficient top-level depth: '+result.skipped+'\n'+(result.open?'Position remains open; marked at last observed bid. ':'')+'Uses next observed ask/bid, assumed displayed liquidity and entered fees. No fill guarantee; no real orders.'}catch(e){el('flowTestOutput').textContent=e.message}};

// Active strategy panes are separate from manually added formula indicators.
// Samples use the same normalized rolling CVD and book imbalance as the scanner.
let activeFlow=rawRead('volumeBreakoutActive',null),flowContext='',flowTimer=null,flowRequest=null,flowLatest=null,flowPending=false;
const paneSampleKey='marketlab-breakout-v1-pane-samples';
function validFlow(p){return p&&Number.isInteger(p.window)&&p.window>=60&&p.window<=1800&&Number.isInteger(p.levels)&&p.levels>=1&&p.levels<=20&&Number.isFinite(p.cvd)&&p.cvd>=0&&p.cvd<=1&&Number.isFinite(p.obi)&&p.obi>=-1&&p.obi<=1}
if(!validFlow(activeFlow))activeFlow=null;
function flowTarget(){return activeFlow&&selected?.source==='polymarket'&&selected.condition?{id:String(selected.id),condition:String(selected.condition),label:selected.label,p:activeFlow}:null}
function flowKey(target){return JSON.stringify([target.id,target.p.window,target.p.levels])}
function cleanPoint(row){
 const cvd=Number.isFinite(row.cvd_ratio)&&Math.abs(row.cvd_ratio)<=1&&Number.isFinite(row.trade_end)?row.cvd_ratio:null;
 const obi=Number.isFinite(row.obi)&&Math.abs(row.obi)<=1&&Number.isFinite(row.book_time)?row.obi:null;
 return {time:Number(row.time),trade_end:Number(row.trade_end),book_time:Number(row.book_time),cvd_ratio:cvd,obi,cvd:Number.isFinite(row.cvd)?row.cvd:null,trades:Number.isFinite(row.trades)?row.trades:null,bid_depth:Number.isFinite(row.bid_depth)?row.bid_depth:null,ask_depth:Number.isFinite(row.ask_depth)?row.ask_depth:null};
}
function flowHistory(target){
 const key=flowKey(target),all=getLocal(paneSampleKey,{}),scan=getLocal(samplesKey,{});
 const scanKey=sampleKey(target,target.p);
 const combined=[...(Array.isArray(scan?.[scanKey]?.samples)?scan[scanKey].samples:[]),...(Array.isArray(all?.[key])?all[key]:[])];
 const unique=new Map();for(const raw of combined){if(!raw)continue;const row=cleanPoint(raw);if(Number.isFinite(row.time)&&(row.cvd_ratio!==null||row.obi!==null))unique.set(row.time,row)}
 return [...unique.values()].sort((a,b)=>a.time-b.time).slice(-300)
}
function keepFlowSample(target,row){
 if(String(row.id)!==target.id||String(row.condition).toLowerCase()!==target.condition.toLowerCase())return;
 const point=cleanPoint(row);if(!Number.isFinite(point.time)||(point.cvd_ratio===null&&point.obi===null))return;
 let all=getLocal(paneSampleKey,{});if(!all||typeof all!=='object'||Array.isArray(all))all={};
 const key=flowKey(target),list=flowHistory(target).filter(x=>x.time!==point.time);list.push(point);delete all[key];all[key]=list.sort((a,b)=>a.time-b.time).slice(-300);
 for(const k of Object.keys(all).slice(0,Math.max(0,Object.keys(all).length-20)))delete all[k];
 try{putLocal(paneSampleKey,all)}catch{}
}
function flowClock(t){return new Date(t*1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',second:'2-digit'})}
function paintFlow(canvas,history,field,threshold,now){
 const {ctx,w,h}=setup(canvas),left=8,right=w-49,top=10,bottom=h-23,pw=right-left,ph=bottom-top;
 if(pw<=0||ph<=0)return;
 const timeField=field==='cvd_ratio'?'trade_end':'book_time';
 const points=history.filter(x=>Number.isFinite(x[field])&&Number.isFinite(x[timeField])).map(x=>({t:x[timeField],v:x[field]})).sort((a,b)=>a.t-b.t);
 const end=Math.max(now,points.at(-1)?.t||0),start=end-3600,visible=points.filter(x=>x.t>=start&&x.t<=end);
 const x=t=>left+(t-start)/3600*pw,y=v=>top+(1-v)/2*ph;
 ctx.font='11px system-ui';ctx.textBaseline='middle';ctx.textAlign='left';
 for(const v of [1,0,-1]){ctx.strokeStyle='#303c4c';ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(right,y(v));ctx.stroke();ctx.fillStyle='#9baabd';ctx.fillText(Math.round(v*100)+'%',right+4,y(v))}
 ctx.setLineDash([4,3]);for(const v of [threshold,-threshold]){ctx.strokeStyle=v>=0?'#35c8a4':'#ed6575';ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(right,y(v));ctx.stroke()}ctx.setLineDash([]);
 for(const [i,t] of [start,(start+end)/2,end].entries()){ctx.textAlign=i===0?'left':i===2?'right':'center';ctx.fillStyle='#9baabd';ctx.fillText(new Date(t*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}),x(t),h-10)}
 ctx.save();ctx.beginPath();ctx.rect(left,top,pw,ph);ctx.clip();ctx.strokeStyle=field==='cvd_ratio'?'#65cbb7':'#9aaaff';ctx.lineWidth=1.6;let previous=null;
 for(const v of visible){if(previous&&v.t-previous.t<=90&&v.t>previous.t){ctx.beginPath();ctx.moveTo(x(previous.t),y(previous.v));ctx.lineTo(x(v.t),y(v.v));ctx.stroke()}ctx.fillStyle=v.v>=0?'#35c8a4':'#ed6575';ctx.beginPath();ctx.arc(x(v.t),y(v.v),2.6,0,Math.PI*2);ctx.fill();previous=v}ctx.restore();
 if(!visible.length){ctx.textAlign='center';ctx.fillStyle='#9baabd';ctx.fillText('No verified observations in the last hour',left+pw/2,top+ph/2)}
}
function drawFlow(){
 const target=flowTarget(),panel=el('flowIndicatorPanes');
 panel.hidden=!activeFlow||profileSource!=='polymarket';el('flowCvdPane').hidden=!!activeFlow?.hideCvd;el('flowObiPane').hidden=!!activeFlow?.hideObi;
 if(panel.hidden)return;
 const p=activeFlow,now=Date.now()/1000;
 el('flowCvdTitle').textContent='CVD ratio · '+p.window/60+' min · ±'+Math.round(p.cvd*100)+'%';
 el('flowObiTitle').textContent='OBI · '+p.levels+' levels per side · buy depth ≥'+((1+p.obi)*50).toFixed(1)+'%';
 el('flowIndicatorMarket').textContent=target?.label||'Select a Polymarket outcome';
 const history=target?flowHistory(target):[];
 for(const [field,id,threshold,stamp] of [['cvd_ratio','flowCvd',p.cvd,'trade_end'],['obi','flowObi',p.obi,'book_time']]){
   const latest=flowLatest&&target&&flowLatest.id===target.id?flowLatest:null;
   const val=latest?.[field],fresh=Number.isFinite(val)&&Number.isFinite(latest?.[stamp])&&now-latest[stamp]<=120&&latest[stamp]<=now+5;
   const out=el(id+'Value');out.textContent=fresh?signed(val):'—';out.classList.toggle('flow-positive',fresh&&val>=threshold&&val>0);out.classList.toggle('flow-negative',fresh&&val<=-threshold&&val<0);
   let detail;
   if(fresh&&field==='cvd_ratio')detail='Delta '+shares(latest.cvd)+' shares · '+latest.trades+' trades · '+flowClock(latest.trade_end);
   else if(fresh)detail='Bid depth '+shares(latest.bid_depth)+' / ask depth '+shares(latest.ask_depth)+' shares · '+flowClock(latest.book_time);
   else detail=target?(latest?.[field==='cvd_ratio'?'cvd_error':'obi_error']||'Waiting for a fresh observation'):'Open a Polymarket market';
   el(id+'Readout').textContent=detail;
   paintFlow(el(id+'Chart'),history,field,threshold,now);
 }
}
function stopFlowRequest(){if(flowTimer!==null)clearTimeout(flowTimer);flowTimer=null;if(flowRequest){flowRequest.abort();flowRequest=null}flowPending=false}
function scheduleFlow(ms=FLOW_REFRESH_MS){if(flowTimer!==null)clearTimeout(flowTimer);flowTimer=setTimeout(()=>{flowTimer=null;void pollFlow()},ms)}
async function pollFlow(){
 const target=flowTarget();if(!target||document.hidden){if(activeFlow)scheduleFlow();return}
 if(scanController||busy){scheduleFlow(FLOW_REFRESH_MS);return}
 if(flowRequest)return;
 const started=performance.now(),controller=new AbortController();flowRequest=controller;flowPending=true;el('flowIndicatorStatus').textContent='Updating signed trades and order book…';
 try{
   const q=new URLSearchParams({token:target.id,condition:target.condition,window:String(target.p.window),levels:String(target.p.levels)});
   const response=await fetch('/api/strategies/order-flow-indicators?'+q,{signal:controller.signal}),row=await response.json();
   if(!response.ok)throw Error(typeof row.detail==='string'?row.detail:'Indicator data unavailable');
   if(flowRequest!==controller||controller.signal.aborted||flowContext!==flowKey(target))return;
   if(String(row.id)!==target.id||String(row.condition).toLowerCase()!==target.condition.toLowerCase())throw Error('Indicator market mismatch');
   flowLatest={...row,...cleanPoint(row)};keepFlowSample(target,row);
   el('flowIndicatorStatus').textContent='Observed '+flowClock(row.time)+' · refresh every 5 s while visible';drawFlow();
 }catch(e){if(flowRequest===controller&&!controller.signal.aborted){flowLatest=null;el('flowIndicatorStatus').textContent=e.message;drawFlow()}}
 finally{if(flowRequest===controller){flowRequest=null;flowPending=false;scheduleFlow(Math.max(0,FLOW_REFRESH_MS-(performance.now()-started)))}}
}
function syncFlow(force=false){
 const target=flowTarget(),key=target?flowKey(target):'';
 if(!force&&flowContext===key){drawFlow();return}
 stopFlowRequest();flowContext=key;flowLatest=null;
 el('flowIndicatorStatus').textContent=target?'Waiting for live data':activeFlow?'Open a Polymarket outcome':'';
 drawFlow();if(target)scheduleFlow(100)
}
function activateFlow(p){if(!validFlow(p))return;activeFlow={window:p.window,levels:p.levels,cvd:p.cvd,obi:p.obi,baselinePeriod:p.baselinePeriod,cvdCandles:p.cvdCandles};rawStore('volumeBreakoutActive',activeFlow);syncFlow(true)}
function seedFlow(row,p,live=false){const target=flowTarget();if(!target||target.id!==String(row.id)||target.p.window!==p.window||target.p.levels!==p.levels)return;keepFlowSample(target,row);if(!flowLatest||Number(row.time)>=Number(flowLatest.time)){flowLatest={...row,...cleanPoint(row)};el('flowIndicatorStatus').textContent=(live?'Observed ':'Scan observation ')+flowClock(row.time)+(live?' · refresh every 5 s while visible':' · live refresh follows');drawFlow()}}
el('hideFlowPanes').onclick=()=>{activeFlow=null;rawStore('volumeBreakoutActive',null);syncFlow(true)};
function hideOneFlow(key){if(!activeFlow)return;activeFlow={...activeFlow,[key]:true};if(activeFlow.hideCvd&&activeFlow.hideObi)activeFlow=null;rawStore('volumeBreakoutActive',activeFlow);syncFlow(true)}
el('hideCvdPane').onclick=()=>hideOneFlow('hideCvd');el('hideObiPane').onclick=()=>hideOneFlow('hideObi');
window.addEventListener('marketlab:market',()=>syncFlow());
window.addEventListener('resize',drawFlow);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopFlowRequest();else syncFlow(true)});

refreshTestMarkets();syncFlow(true);
})();
+p.volumeMin.toLocaleString('en-US')+'…');
   let cursor='';const anchor=Math.floor(Date.now()/1000),seen=new Set();
   do{
     if(controller.signal.aborted)break;
     const q=new URLSearchParams({levels:String(p.levels),obi:String(p.obi),cursor,anchor:String(anchor)});
     const pageStarted=performance.now();
     const data=await fetchScanPage(q,controller.signal);
     if(controller.signal.aborted)break;
     if(!Array.isArray(data.rows))throw Error('Invalid scanner response');
     const before=new Set(snapshotRows.keys());
     const n=renderResults(data,p);
     for(const [id,row] of snapshotRows)if(!before.has(id))seedFlow(row,p);
     aggregate.rows=[...snapshotRows.values()];
     for(const k of ['checked','contracts','skipped','obi_filtered','candidates','invalid_contracts'])aggregate[k]+=Number(data[k])||0;
     aggregate.updated=data.updated;pages++;
     show(summary(data.next_cursor?'Scanning · ':'Complete · ',n));
     cursor=data.next_cursor||'';if(cursor){if(seen.has(cursor))throw Error('Repeated market cursor');seen.add(cursor);await waitScanPage(Math.max(0,FLOW_REFRESH_MS-(performance.now()-pageStarted)),controller.signal)}
   }while(cursor);
   if(!controller.signal.aborted){const saved=saveSamples([...snapshotRows.values()],p);refreshTestMarkets();show(el('strategyStatus').textContent+' · '+new Date(aggregate.updated*1000).toLocaleTimeString()+(saved?'':' · storage unavailable'))}
 }catch(e){if(!controller.signal.aborted)show((pages?'Partial scan · '+aggregate.contracts+' contracts · ':'')+e.message,true)}
 finally{
   if(controller.signal.aborted){const n=snapshotRows.size;if(p&&aggregate.rows.length){saveSamples([...snapshotRows.values()],p);refreshTestMarkets()}show(summary('Stopped · ',n))}
   scanController=null;setBusy(false);drawSnapshots();if(flowTarget())scheduleFlow(100)
 }
};
async function capture(target){if(recordTarget!==target)return;if(document.hidden){recordTimer=setTimeout(()=>capture(target),30000);return}if(selected?.source!=='polymarket'||selected?.id!==target.id){stopRecord();show('Recording stopped: selected market changed.');return}if(busy){recordTimer=setTimeout(()=>capture(target),30000);return}setBusy(true);try{const data=await api(query(target.p,target));if(recordTarget!==target)return;const saved=saveSamples(data.rows||[],target.p,target.label);refreshTestMarkets();if(!saved){stopRecord();show('Recording stopped: browser storage unavailable.',true);return}if(data.rows?.length){const row={...data.rows[0],label:target.label};renderResults({...data,rows:[row]},target.p);show('Recording '+target.label+' · '+new Date(row.time*1000).toLocaleTimeString()+' · CVD '+signed(row.cvd_ratio)+' · OBI '+signed(row.obi))}else show('Recording: data unavailable for this sample; no synthetic values saved.',true)}catch(e){show('Recording: '+e.message,true)}finally{setBusy(false);if(recordTarget===target)recordTimer=setTimeout(()=>capture(target),30000)}}
el('recordFlow').onclick=()=>{if(recordTarget){stopRecord();show('Recording stopped. Saved samples retained.');return}if(busy)return;try{if(selected?.source!=='polymarket'||!selected.condition)throw Error('Open a live Polymarket outcome first.');const p=settings();recordTarget={id:selected.id,condition:selected.condition,label:selected.label,p};el('recordFlow').textContent='Stop recording';show('Recording sampled quotes every 30 s while this tab is visible…');void capture(recordTarget)}catch(e){show(e.message,true)}};
// Long-only sample simulation. Signal at t; hypothetical execution at next sample only.
function paperTest(raw,p){
 const rows=raw.filter(x=>[x.time,x.bid,x.ask,x.bid_size,x.ask_size,x.book_time,x.trade_end].every(Number.isFinite)&&x.bid>=0&&x.ask<=1&&x.bid<x.ask&&x.bid_size>0&&x.ask_size>0).sort((a,b)=>a.time-b.time);
 if(rows.length<3)throw Error('At least three recorded snapshots are required. More samples are needed for meaningful results.');
 let qty=0,basis=0,realized=0,closed=0,wins=0,entries=0,gaps=0,skipped=0,peak=0,drawdown=0;
 for(let i=1;i<rows.length;i++){
   const prev=rows[i-1],cur=rows[i],gap=cur.time-prev.time;
   if(gap<=0||gap>120){gaps++;continue}
   const signal=match(prev,p,'buy');
   if(qty===0&&signal){if(cur.ask_size>=p.qty){qty=p.qty;basis=qty*cur.ask*(1+p.fee);entries++}else skipped++}
   else if(qty>0&&!signal){if(cur.bid_size>=qty){const gain=qty*cur.bid*(1-p.fee)-basis;realized+=gain;closed++;if(gain>0)wins++;qty=0;basis=0}else skipped++}
   const mark=realized+(qty?qty*cur.bid*(1-p.fee)-basis:0);peak=Math.max(peak,mark);drawdown=Math.max(drawdown,peak-mark)
 }
 const last=rows.at(-1),unrealized=qty?qty*last.bid*(1-p.fee)-basis:0;
 return {samples:rows.length,start:rows[0].time,end:last.time,entries,closed,wins,realized,unrealized,open:qty>0,gaps,skipped,drawdown}
}
el('testStrategy').onclick=()=>{el('strategyTestPanel').hidden=!el('strategyTestPanel').hidden;refreshTestMarkets();if(!el('flowTestMarket').options.length)el('flowTestOutput').textContent='No recorded snapshots yet. Scan or record an open Polymarket market first.'};
el('runFlowTest').onclick=()=>{try{const p=settings(),all=getLocal(samplesKey,{}),series=all[el('flowTestMarket').value];if(!series)throw Error('Choose a recorded outcome');if(series.window!==p.window||series.levels!==p.levels)throw Error('Select the recorded trade window and number of book levels before testing.');const result=paperTest(series.samples,p);el('flowTestOutput').textContent='Sample-based paper test · long only (buy selected outcome)\n'+new Date(result.start*1000).toLocaleString()+' — '+new Date(result.end*1000).toLocaleString()+' · '+result.samples+' snapshots\nEntries: '+result.entries+' · Closed trades: '+result.closed+' · Win rate: '+(result.closed?(result.wins/result.closed*100).toFixed(1)+'%':'—')+'\nRealized P&L: '+money(result.realized)+' · Open position mark: '+money(result.unrealized)+'\nMax observed drawdown: '+money(result.drawdown)+' · Gaps >120 s or duplicates: '+result.gaps+' · Insufficient top-level depth: '+result.skipped+'\n'+(result.open?'Position remains open; marked at last observed bid. ':'')+'Uses next observed ask/bid, assumed displayed liquidity and entered fees. No fill guarantee; no real orders.'}catch(e){el('flowTestOutput').textContent=e.message}};

// Active strategy panes are separate from manually added formula indicators.
// Samples use the same normalized rolling CVD and book imbalance as the scanner.
let activeFlow=rawRead('volumeBreakoutActive',null),flowContext='',flowTimer=null,flowRequest=null,flowLatest=null,flowPending=false;
const paneSampleKey='marketlab-breakout-v1-pane-samples';
function validFlow(p){return p&&Number.isInteger(p.window)&&p.window>=60&&p.window<=1800&&Number.isInteger(p.levels)&&p.levels>=1&&p.levels<=20&&Number.isFinite(p.cvd)&&p.cvd>=0&&p.cvd<=1&&Number.isFinite(p.obi)&&p.obi>=0&&p.obi<=1}
if(!validFlow(activeFlow))activeFlow=null;
function flowTarget(){return activeFlow&&selected?.source==='polymarket'&&selected.condition?{id:String(selected.id),condition:String(selected.condition),label:selected.label,p:activeFlow}:null}
function flowKey(target){return JSON.stringify([target.id,target.p.window,target.p.levels])}
function cleanPoint(row){
 const cvd=Number.isFinite(row.cvd_ratio)&&Math.abs(row.cvd_ratio)<=1&&Number.isFinite(row.trade_end)?row.cvd_ratio:null;
 const obi=Number.isFinite(row.obi)&&Math.abs(row.obi)<=1&&Number.isFinite(row.book_time)?row.obi:null;
 return {time:Number(row.time),trade_end:Number(row.trade_end),book_time:Number(row.book_time),cvd_ratio:cvd,obi,cvd:Number.isFinite(row.cvd)?row.cvd:null,trades:Number.isFinite(row.trades)?row.trades:null,bid_depth:Number.isFinite(row.bid_depth)?row.bid_depth:null,ask_depth:Number.isFinite(row.ask_depth)?row.ask_depth:null};
}
function flowHistory(target){
 const key=flowKey(target),all=getLocal(paneSampleKey,{}),scan=getLocal(samplesKey,{});
 const combined=[...(Array.isArray(scan?.[key]?.samples)?scan[key].samples:[]),...(Array.isArray(all?.[key])?all[key]:[])];
 const unique=new Map();for(const raw of combined){if(!raw)continue;const row=cleanPoint(raw);if(Number.isFinite(row.time)&&(row.cvd_ratio!==null||row.obi!==null))unique.set(row.time,row)}
 return [...unique.values()].sort((a,b)=>a.time-b.time).slice(-300)
}
function keepFlowSample(target,row){
 if(String(row.id)!==target.id||String(row.condition).toLowerCase()!==target.condition.toLowerCase())return;
 const point=cleanPoint(row);if(!Number.isFinite(point.time)||(point.cvd_ratio===null&&point.obi===null))return;
 let all=getLocal(paneSampleKey,{});if(!all||typeof all!=='object'||Array.isArray(all))all={};
 const key=flowKey(target),list=flowHistory(target).filter(x=>x.time!==point.time);list.push(point);delete all[key];all[key]=list.sort((a,b)=>a.time-b.time).slice(-300);
 for(const k of Object.keys(all).slice(0,Math.max(0,Object.keys(all).length-20)))delete all[k];
 try{putLocal(paneSampleKey,all)}catch{}
}
function flowClock(t){return new Date(t*1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',second:'2-digit'})}
function paintFlow(canvas,history,field,threshold,now){
 const {ctx,w,h}=setup(canvas),left=8,right=w-49,top=10,bottom=h-23,pw=right-left,ph=bottom-top;
 if(pw<=0||ph<=0)return;
 const timeField=field==='cvd_ratio'?'trade_end':'book_time';
 const points=history.filter(x=>Number.isFinite(x[field])&&Number.isFinite(x[timeField])).map(x=>({t:x[timeField],v:x[field]})).sort((a,b)=>a.t-b.t);
 const end=Math.max(now,points.at(-1)?.t||0),start=end-3600,visible=points.filter(x=>x.t>=start&&x.t<=end);
 const x=t=>left+(t-start)/3600*pw,y=v=>top+(1-v)/2*ph;
 ctx.font='11px system-ui';ctx.textBaseline='middle';ctx.textAlign='left';
 for(const v of [1,0,-1]){ctx.strokeStyle='#303c4c';ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(right,y(v));ctx.stroke();ctx.fillStyle='#9baabd';ctx.fillText(Math.round(v*100)+'%',right+4,y(v))}
 ctx.setLineDash([4,3]);for(const v of [threshold,-threshold]){ctx.strokeStyle=v>=0?'#35c8a4':'#ed6575';ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(right,y(v));ctx.stroke()}ctx.setLineDash([]);
 for(const [i,t] of [start,(start+end)/2,end].entries()){ctx.textAlign=i===0?'left':i===2?'right':'center';ctx.fillStyle='#9baabd';ctx.fillText(new Date(t*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}),x(t),h-10)}
 ctx.save();ctx.beginPath();ctx.rect(left,top,pw,ph);ctx.clip();ctx.strokeStyle=field==='cvd_ratio'?'#65cbb7':'#9aaaff';ctx.lineWidth=1.6;let previous=null;
 for(const v of visible){if(previous&&v.t-previous.t<=90&&v.t>previous.t){ctx.beginPath();ctx.moveTo(x(previous.t),y(previous.v));ctx.lineTo(x(v.t),y(v.v));ctx.stroke()}ctx.fillStyle=v.v>=0?'#35c8a4':'#ed6575';ctx.beginPath();ctx.arc(x(v.t),y(v.v),2.6,0,Math.PI*2);ctx.fill();previous=v}ctx.restore();
 if(!visible.length){ctx.textAlign='center';ctx.fillStyle='#9baabd';ctx.fillText('No verified observations in the last hour',left+pw/2,top+ph/2)}
}
function drawFlow(){
 const target=flowTarget(),panel=el('flowIndicatorPanes');
 panel.hidden=!activeFlow||profileSource!=='polymarket';el('flowCvdPane').hidden=!!activeFlow?.hideCvd;el('flowObiPane').hidden=!!activeFlow?.hideObi;
 if(panel.hidden)return;
 const p=activeFlow,now=Date.now()/1000;
 el('flowCvdTitle').textContent='CVD ratio · '+p.window/60+' min · ±'+Math.round(p.cvd*100)+'%';
 el('flowObiTitle').textContent='OBI · '+p.levels+' levels per side · buy depth ≥'+((1+p.obi)*50).toFixed(1)+'%';
 el('flowIndicatorMarket').textContent=target?.label||'Select a Polymarket outcome';
 const history=target?flowHistory(target):[];
 for(const [field,id,threshold,stamp] of [['cvd_ratio','flowCvd',p.cvd,'trade_end'],['obi','flowObi',p.obi,'book_time']]){
   const latest=flowLatest&&target&&flowLatest.id===target.id?flowLatest:null;
   const val=latest?.[field],fresh=Number.isFinite(val)&&Number.isFinite(latest?.[stamp])&&now-latest[stamp]<=120&&latest[stamp]<=now+5;
   const out=el(id+'Value');out.textContent=fresh?signed(val):'—';out.classList.toggle('flow-positive',fresh&&val>=threshold&&val>0);out.classList.toggle('flow-negative',fresh&&val<=-threshold&&val<0);
   let detail;
   if(fresh&&field==='cvd_ratio')detail='Delta '+shares(latest.cvd)+' shares · '+latest.trades+' trades · '+flowClock(latest.trade_end);
   else if(fresh)detail='Bid depth '+shares(latest.bid_depth)+' / ask depth '+shares(latest.ask_depth)+' shares · '+flowClock(latest.book_time);
   else detail=target?(latest?.[field==='cvd_ratio'?'cvd_error':'obi_error']||'Waiting for a fresh observation'):'Open a Polymarket market';
   el(id+'Readout').textContent=detail;
   paintFlow(el(id+'Chart'),history,field,threshold,now);
 }
}
function stopFlowRequest(){if(flowTimer!==null)clearTimeout(flowTimer);flowTimer=null;if(flowRequest){flowRequest.abort();flowRequest=null}flowPending=false}
function scheduleFlow(ms=FLOW_REFRESH_MS){if(flowTimer!==null)clearTimeout(flowTimer);flowTimer=setTimeout(()=>{flowTimer=null;void pollFlow()},ms)}
async function pollFlow(){
 const target=flowTarget();if(!target||document.hidden){if(activeFlow)scheduleFlow();return}
 if(scanController||busy){scheduleFlow(FLOW_REFRESH_MS);return}
 if(flowRequest)return;
 const started=performance.now(),controller=new AbortController();flowRequest=controller;flowPending=true;el('flowIndicatorStatus').textContent='Updating signed trades and order book…';
 try{
   const q=new URLSearchParams({token:target.id,condition:target.condition,window:String(target.p.window),levels:String(target.p.levels)});
   const response=await fetch('/api/strategies/order-flow-indicators?'+q,{signal:controller.signal}),row=await response.json();
   if(!response.ok)throw Error(typeof row.detail==='string'?row.detail:'Indicator data unavailable');
   if(flowRequest!==controller||controller.signal.aborted||flowContext!==flowKey(target))return;
   if(String(row.id)!==target.id||String(row.condition).toLowerCase()!==target.condition.toLowerCase())throw Error('Indicator market mismatch');
   flowLatest={...row,...cleanPoint(row)};keepFlowSample(target,row);
   el('flowIndicatorStatus').textContent='Observed '+flowClock(row.time)+' · refresh every 5 s while visible';drawFlow();
 }catch(e){if(flowRequest===controller&&!controller.signal.aborted){flowLatest=null;el('flowIndicatorStatus').textContent=e.message;drawFlow()}}
 finally{if(flowRequest===controller){flowRequest=null;flowPending=false;scheduleFlow(Math.max(0,FLOW_REFRESH_MS-(performance.now()-started)))}}
}
function syncFlow(force=false){
 const target=flowTarget(),key=target?flowKey(target):'';
 if(!force&&flowContext===key){drawFlow();return}
 stopFlowRequest();flowContext=key;flowLatest=null;
 el('flowIndicatorStatus').textContent=target?'Waiting for live data':activeFlow?'Open a Polymarket outcome':'';
 drawFlow();if(target)scheduleFlow(100)
}
function activateFlow(p){if(!validFlow(p))return;activeFlow={window:p.window,levels:p.levels,cvd:p.cvd,obi:p.obi};rawStore('volumeBreakoutActive',activeFlow);syncFlow(true)}
function seedFlow(row,p,live=false){const target=flowTarget();if(!target||target.id!==String(row.id)||target.p.window!==p.window||target.p.levels!==p.levels)return;keepFlowSample(target,row);if(!flowLatest||Number(row.time)>=Number(flowLatest.time)){flowLatest={...row,...cleanPoint(row)};el('flowIndicatorStatus').textContent=(live?'Observed ':'Scan observation ')+flowClock(row.time)+(live?' · refresh every 5 s while visible':' · live refresh follows');drawFlow()}}
el('hideFlowPanes').onclick=()=>{activeFlow=null;rawStore('volumeBreakoutActive',null);syncFlow(true)};
function hideOneFlow(key){if(!activeFlow)return;activeFlow={...activeFlow,[key]:true};if(activeFlow.hideCvd&&activeFlow.hideObi)activeFlow=null;rawStore('volumeBreakoutActive',activeFlow);syncFlow(true)}
el('hideCvdPane').onclick=()=>hideOneFlow('hideCvd');el('hideObiPane').onclick=()=>hideOneFlow('hideObi');
window.addEventListener('marketlab:market',()=>syncFlow());
window.addEventListener('resize',drawFlow);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopFlowRequest();else syncFlow(true)});

refreshTestMarkets();syncFlow(true);
})();
