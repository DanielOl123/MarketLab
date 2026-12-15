'use strict';
// A separate read-only strategy workspace; existing chart settings remain untouched.
(()=>{
const el=id=>document.getElementById(id);
const fields=['flowWindow','flowLevels','flowCvd','flowObi'];
const settingsKey='marketlab-strategies-v2-settings',samplesKey='marketlab-strategies-v1-samples';
function getLocal(key,def){try{return JSON.parse(localStorage.getItem(key))??def}catch{return def}}
function putLocal(key,value){localStorage.setItem(key,JSON.stringify(value))}
const old=getLocal(settingsKey,{});
for(const k of fields)if(old&&Object.hasOwn(old,k))el(k).value=String(old[k]);
function settings(){
 const n=(id,min,max,integer=false)=>{const v=Number(el(id).value);if(!el(id).value||!Number.isFinite(v)||v<min||v>max||(integer&&!Number.isInteger(v)))throw Error('Check '+el(id).parentElement.firstChild.textContent);return v};
 const p={window:n('flowWindow',60,1800,true),levels:n('flowLevels',1,20,true),cvd:n('flowCvd',0,100)/100,obi:n('flowObi',0,100)/100,direction:'both',qty:10,fee:0};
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
 if(!row||!Number.isFinite(row.cvd_ratio)||!Number.isFinite(row.obi)||!Number.isFinite(row.spread)||!Number.isFinite(row.bid_depth)||!Number.isFinite(row.ask_depth)||!Number.isFinite(row.trades))return null;
 if(row.trades<1||row.spread<=0||Math.min(row.bid_depth,row.ask_depth)<=0)return null;
 const buy=row.cvd_ratio>0&&row.obi>0&&row.cvd_ratio>=p.cvd&&row.obi>=p.obi;
 const sell=row.cvd_ratio<0&&row.obi<0&&row.cvd_ratio<=-p.cvd&&row.obi<=-p.obi;
 if((buy&&direction!=='sell')||(sell&&direction!=='buy'))return {side:buy?'Buy pressure':'Sell pressure',score:Math.min(Math.abs(row.cvd_ratio),Math.abs(row.obi))*100};
 return null
}
function sampleKey(r,p){return JSON.stringify([r.id,p.window,p.levels])}
function saveSamples(rows,p,label){
 let all=getLocal(samplesKey,{});if(!all||typeof all!=='object'||Array.isArray(all))all={};
 for(const r of rows){
   const key=sampleKey(r,p),previous=all[key];
   const list=Array.isArray(previous?.samples)?previous.samples:[];
   const sample={time:r.time,book_time:r.book_time,trade_end:r.trade_end,bid:r.bid,ask:r.ask,bid_size:r.bid_size,ask_size:r.ask_size,bid_depth:r.bid_depth,ask_depth:r.ask_depth,spread:r.spread,obi:r.obi,cvd_ratio:r.cvd_ratio,cvd:r.cvd,trades:r.trades};
   if(!Number.isFinite(sample.time)||!Number.isFinite(sample.bid)||!Number.isFinite(sample.ask)||!Number.isFinite(sample.book_time))continue;
   if(!list.some(x=>x.time===sample.time)){list.push(sample);list.sort((a,b)=>a.time-b.time)}
   delete all[key];all[key]={label:label||previous?.label||r.label,id:r.id,condition:r.condition,window:p.window,levels:p.levels,samples:list.slice(-300)};
 }
 for(const k of Object.keys(all).slice(0,Math.max(0,Object.keys(all).length-24)))delete all[k];
 try{putLocal(samplesKey,all);return true}catch{return false}
}
function refreshTestMarkets(){const select=el('flowTestMarket'),old=select.value,all=getLocal(samplesKey,{});select.replaceChildren();for(const [key,value] of Object.entries(all||{})){if(!Array.isArray(value.samples)||!value.samples.length)continue;select.add(new Option(value.label+' · '+(value.window/60)+'m · '+value.levels+' levels · '+value.samples.length+' snapshots',key))}if([...select.options].some(o=>o.value===old))select.value=old;el('runFlowTest').disabled=!select.options.length}
let busy=false,recordTimer=null,recordTarget=null,scanController=null;
function stopRecord(){if(recordTimer!==null)clearTimeout(recordTimer);recordTimer=null;recordTarget=null;el('recordFlow').textContent='Record selected market'}
function setBusy(on){busy=on;el('useStrategy').disabled=on&&!scanController;el('useStrategy').textContent=scanController?'Stop search':'Use strategy';el('runFlowTest').disabled=on||!el('flowTestMarket').options.length}
function openOutcome(row){stopRecord();cancelDrawing();saveChartView();if(profileSource!=='polymarket')openSource('polymarket');clearTimeout(searchTimer);++searchId;selected={source:'polymarket',id:String(row.id),condition:String(row.condition),label:String(row.label)};rememberMarket(selected,el('interval').value);el('query').value=selected.label;el('results').hidden=true;loadMarket(true);el('chart').scrollIntoView({block:'nearest'})}
function endSort(a,b){const x=Number.isFinite(a.end_time)?a.end_time:Infinity,y=Number.isFinite(b.end_time)?b.end_time:Infinity;if(x!==y)return x<y?-1:1;return b.signal.score-a.signal.score||a.spread-b.spread||String(a.id).localeCompare(String(b.id))}
function endLabel(row){if(!Number.isFinite(row.end_time))return 'End date unavailable';const raw=String(row.end_date||'');if(/^\d{4}-\d{2}-\d{2}$/.test(raw))return 'Ends '+raw+' (date only)';return 'Ends '+new Date(row.end_time*1000).toLocaleString()}
function renderResults(data,p){const out=el('strategyResults');out.replaceChildren();const ranked=data.rows.map(r=>({...r,signal:match(r,p)})).filter(r=>r.signal).sort(endSort);for(const row of ranked){const block=document.createElement('div');block.className='strategy-result';const body=document.createElement('div'),title=document.createElement('strong');title.textContent=row.label;const line=document.createElement('div');line.className='strategy-match';line.textContent=row.signal.side+' · Match '+row.signal.score.toFixed(1)+'/100';const detail=document.createElement('div');detail.className='muted';detail.textContent='CVD '+shares(row.cvd)+' shares ('+signed(row.cvd_ratio)+') · OBI '+signed(row.obi)+' · Bid / ask '+pct(row.bid)+' / '+pct(row.ask)+' · Spread '+(row.spread*100).toFixed(2)+'¢ · Depth '+shares(row.bid_depth)+' / '+shares(row.ask_depth)+' · '+row.trades+' trades · '+new Date(row.time*1000).toLocaleTimeString();const expiry=document.createElement('div');expiry.className='muted';expiry.textContent=endLabel(row);body.append(title,expiry,line,detail);const b=document.createElement('button');b.textContent='Open chart';b.onclick=()=>openOutcome(row);block.append(body,b);out.append(block)}if(!ranked.length){const msg=document.createElement('div');msg.className='muted';msg.textContent=data.rows.length?'No outcomes meet these thresholds. Adjust filters or scan again.':'No verified matching outcomes so far.';out.append(msg)}return ranked.length}
function query(p,target){const q=new URLSearchParams({window:String(p.window),levels:String(p.levels)});if(target){q.set('token',target.id);q.set('condition',target.condition)}return '/api/strategies/order-flow?'+q}
el('strategiesToggle').onclick=()=>{el('strategiesPanel').hidden=!el('strategiesPanel').hidden;el('strategiesToggle').setAttribute('aria-expanded',String(!el('strategiesPanel').hidden))};
async function fetchScanPage(q,signal){const response=await fetch('/api/strategies/order-flow-page?'+q,{signal});const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Scan request failed ('+response.status+')');return data}
el('useStrategy').onclick=async()=>{
 if(scanController){scanController.abort();el('useStrategy').disabled=true;return}
 if(busy)return;
 let aggregate={rows:[],checked:0,contracts:0,skipped:0,obi_filtered:0,candidates:0,invalid_contracts:0},pages=0,p=null;
 const controller=new AbortController();scanController=controller;setBusy(true);
 function summary(prefix,n){return prefix+aggregate.contracts+' contracts / '+aggregate.checked+' outcomes · '+aggregate.candidates+' OBI candidates · '+n+' matches · '+aggregate.skipped+' unavailable'+(aggregate.invalid_contracts?' · '+aggregate.invalid_contracts+' invalid contracts':'')}
 try{
   p=settings();stopRecord();el('strategyResults').replaceChildren();show('Scanning all active markets with 24h volume ≥ $10,000…');
   let cursor='';const seen=new Set(),results=new Map();
   do{
     if(controller.signal.aborted)break;
     const q=new URLSearchParams({window:String(p.window),levels:String(p.levels),obi:String(p.obi),cursor});
     const data=await fetchScanPage(q,controller.signal);
     if(controller.signal.aborted)break;
     if(!Array.isArray(data.rows))throw Error('Invalid scanner response');
     for(const row of data.rows)results.set(row.id,row);
     aggregate.rows=[...results.values()];
     for(const k of ['checked','contracts','skipped','obi_filtered','candidates','invalid_contracts'])aggregate[k]+=Number(data[k])||0;
     aggregate.updated=data.updated;pages++;
     const n=renderResults(aggregate,p);show(summary(data.next_cursor?'Scanning · ':'Complete · ',n));
     cursor=data.next_cursor||'';if(cursor){if(seen.has(cursor))throw Error('Repeated market cursor');seen.add(cursor)}
   }while(cursor);
   if(!controller.signal.aborted){const saved=saveSamples(aggregate.rows,p);refreshTestMarkets();show(el('strategyStatus').textContent+' · '+new Date(aggregate.updated*1000).toLocaleTimeString()+(saved?'':' · storage unavailable'))}
 }catch(e){if(!controller.signal.aborted)show((pages?'Partial scan · '+aggregate.contracts+' contracts · ':'')+e.message,true)}
 finally{
   if(controller.signal.aborted){const n=p?renderResults(aggregate,p):0;if(p&&aggregate.rows.length){saveSamples(aggregate.rows,p);refreshTestMarkets()}show(summary('Stopped · ',n))}
   scanController=null;setBusy(false)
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
refreshTestMarkets();
})();
