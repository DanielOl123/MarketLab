'use strict';
(()=>{const $=id=>document.getElementById(id),panel=$('automationPanel'),status=$('automationStatus');let busy=false;
function message(t){status.textContent=t;status.hidden=!t;}
async function refresh(){try{const r=await fetch('/api/automation/status',{cache:'no-store'});if(!r.ok)throw Error('Settings unavailable');const s=await r.json();$('autoPower').checked=s.enabled;$('autoPower').disabled=!s.enabled&&(!s.telegram_configured||!s.scheduler_configured);$('autoInterval').value=s.interval_minutes;$('autoPercent').value=s.remaining_percent;}catch(e){message(e.message);}}
async function post(path,data){const r=await fetch('/api/automation/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});if(!r.ok)throw Error((await r.json()).detail||'Request failed');}
async function change(path,data){if(busy)return;busy=true;$('autoPower').disabled=true;message('');try{await post(path,data)}catch(e){message(e.message)}finally{await refresh();busy=false;}}
for(const id of ['autoInterval','autoPercent'])$(id).addEventListener('change',()=>change('preferences',{interval_minutes:Number($('autoInterval').value),remaining_percent:Number($('autoPercent').value),sync:'auto',delay:true,dedup:true}));
$('autoPower').addEventListener('change',()=>change('settings',{enabled:$('autoPower').checked}));
$('automationToggle').addEventListener('click',()=>{panel.hidden=!panel.hidden;$('automationToggle').setAttribute('aria-expanded',String(!panel.hidden));if(!panel.hidden&&!busy)refresh();});})();
