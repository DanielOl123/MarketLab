(()=> {
 const $=id=>document.getElementById(id), power=$('autoPower'), options=$('automationOptions'), panel=$('searchSettingsPanel'), status=$('automationStatus');
 let state={paired:false,enabled:false,configured:false,interval_minutes:30,remaining_percent:10}, challenge=null,busy=false,loaded=false,timer=null,manualTimer=null,manualJob=null;
 function message(value=''){status.textContent=value;status.hidden=!value}
 function draw(){power.checked=state.enabled;power.disabled=busy||!loaded||!state.configured;options.hidden=!state.enabled;$('autoInterval').value=String(state.interval_minutes);$('autoPercent').value=String(state.remaining_percent);$('autoInterval').disabled=busy;$('autoPercent').disabled=busy}
 async function request(path,data){return api('/api/render-automation/'+path,data)}
 async function refresh(){if(busy)return;busy=true;draw();try{state=await request('status');loaded=true;message(state.configured?'':'Telegram or scheduler unavailable')}catch(e){message(e.message)}finally{busy=false;draw()}}
 function searchConfig(){if(discoverySource!=='polymarket')throw Error('Select Polymarket first');return {payload:discoveryPayload(),q:$('query').value.trim().slice(0,100)}}
 async function save(enabled,interval=state.interval_minutes,percent=state.remaining_percent){if(busy)return;busy=true;draw();try{state=await request('settings',{enabled,interval_minutes:interval,remaining_percent:percent,...(enabled?searchConfig():{})});message('')}catch(e){message(e.message)}finally{busy=false;draw()}}
 async function pair(){busy=true;draw();try{challenge=(await request('pair',{})).challenge;$('automationPair').hidden=false;$('automationCode').value='';$('automationCode').focus();message('Enter the code sent to your Telegram.')}catch(e){message(e.message)}finally{busy=false;draw()}}
 power.onchange=()=>{const enabled=power.checked;if(!state.paired){power.checked=false;if(!challenge)pair();else $('automationPair').hidden=false;return}save(enabled)};
 $('automationVerify').onclick=async()=>{if(busy||!challenge)return;busy=true;draw();try{state=await request('verify',{challenge,code:$('automationCode').value});challenge=null;$('automationPair').hidden=true;message('Verified. Turn on Automation.')}catch(e){message(e.message)}finally{busy=false;draw()}};
 $('autoInterval').onchange=()=>save(true,Number($('autoInterval').value),state.remaining_percent);
 $('autoPercent').onchange=()=>save(true,state.interval_minutes,Number($('autoPercent').value));
 $('searchSettingsToggle').addEventListener('click',()=>{if(!panel.hidden)refresh()});
 function update(){if(!state.paired||!state.enabled||discoverySource!=='polymarket')return;clearTimeout(timer);timer=setTimeout(()=>{if(!busy&&state.enabled)save(true)},500)}
 function startManual(){
   if(!state.paired||!state.enabled)return;
   stopManual();manualJob=crypto.randomUUID();const job=manualJob;
   const beat=()=>request('activity',{job,active:true}).catch(()=>{});
   beat();manualTimer=setInterval(beat,30000);
 }
 function stopManual(){clearInterval(manualTimer);if(manualJob){const job=manualJob;manualJob=null;request('activity',{job,active:false}).catch(()=>{})}}
 window.marketlabAutomation={update,startManual,stopManual};
 draw();
 // Load owner state without opening the panel, so a manual search can preempt automation.
 refresh();
})();