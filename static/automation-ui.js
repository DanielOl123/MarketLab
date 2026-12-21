'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const panel = $('automationPanel'), status = $('automationStatus');
  async function refresh() {
    try {
      const r = await fetch('/api/automation/status', {cache:'no-store'});
      if (!r.ok) throw Error();
      const s = await r.json();
      status.textContent = (s.enabled ? 'Enabled' : 'Disabled') +
        ' · Telegram: ' + (s.telegram_configured ? 'Configured' : 'Not configured') +
        ' · Scheduler credentials: ' + (s.scheduler_configured ? 'Configured' : 'Not configured');
      $('autoInterval').value=s.interval_minutes;
      $('autoPercent').value=s.remaining_percent;
      $('autoSync').value=s.sync;
      $('autoDelay').checked=s.delay;
      $('autoDedup').checked=s.dedup;
      $('autoIndependent').hidden=s.sync!=='independent';
      $('autoFilters').value=JSON.stringify(s.filters||{},null,2);
      $('automationEnable').disabled = s.enabled || !s.telegram_configured || !s.scheduler_configured;
      $('automationDisable').disabled = !s.enabled;
    } catch { status.textContent = 'Automation status unavailable'; }
  }
  async function change(enabled) {
    try {
      const r = await fetch('/api/automation/settings', {method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({enabled})});
      if (!r.ok) throw Error();
      await refresh();
    } catch { status.textContent = 'Change rejected or unavailable'; }
  }
  async function save(syncNow) {
    try {
      const data={interval_minutes:Number($('autoInterval').value),remaining_percent:Number($('autoPercent').value),sync:$('autoSync').value,delay:$('autoDelay').checked,dedup:$('autoDedup').checked,sync_now:syncNow};
      if(data.sync==='independent') data.filters=JSON.parse($('autoFilters').value);
      const r=await fetch('/api/automation/preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
      if(!r.ok) throw Error((await r.json()).detail);
      status.textContent='Settings saved';
    } catch(e) {status.textContent='Save failed: '+e.message;}
  }
  $('autoSync').addEventListener('change',()=>{$('autoIndependent').hidden=$('autoSync').value!=='independent';});
  $('autoSave').addEventListener('click',()=>save(false));
  $('autoSyncNow').addEventListener('click',()=>save(true));
  $('automationToggle').addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    $('automationToggle').setAttribute('aria-expanded', String(!panel.hidden));
    if (!panel.hidden) refresh();
  });
  $('automationRefresh').addEventListener('click', refresh);
  $('automationEnable').addEventListener('click', () => change(true));
  $('automationDisable').addEventListener('click', () => change(false));
})();
