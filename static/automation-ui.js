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
      $('automationEnable').disabled = s.enabled || !s.telegram_configured || !s.scheduler_configured;
      $('automationDisable').disabled = !s.enabled;
    } catch { status.textContent = 'Automation status unavailable'; }
  }
  async function change(enabled) {
    const secret = $('automationSecret').value;
    $('automationSecret').value = '';
    try {
      const r = await fetch('/api/automation/settings', {method:'POST',
        headers:{'Content-Type':'application/json','X-Automation-Secret':secret},
        body:JSON.stringify({enabled})});
      if (!r.ok) throw Error();
      await refresh();
    } catch { status.textContent = 'Change rejected or unavailable'; }
  }
  $('automationToggle').addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    $('automationToggle').setAttribute('aria-expanded', String(!panel.hidden));
    if (!panel.hidden) refresh();
  });
  $('automationRefresh').addEventListener('click', refresh);
  $('automationEnable').addEventListener('click', () => change(true));
  $('automationDisable').addEventListener('click', () => change(false));
})();
