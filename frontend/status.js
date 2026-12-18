// AMLPro public platform status page (S12.12.01).
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const OVERALL = {operational: 'All systems operational', degraded: 'Some components are degraded',
    partial_outage: 'Partial outage', major_outage: 'Major outage'};
  const STATUS = {ok: 'Operational', degraded: 'Degraded', down: 'Down'};
  const incident = i => `<div class="card" style="margin-bottom:10px"><b>${esc(i.title)}</b> <span class="muted">· ${esc(i.impact)} impact · ${esc(i.components.join(', '))}</span>
    <div class="muted" style="font-size:13px">Started ${esc(i.started_at.slice(0, 16).replace('T', ' '))} UTC${i.resolved_at ? ` · resolved ${esc(i.resolved_at.slice(0, 16).replace('T', ' '))} UTC` : ''}</div>
    <ul style="margin:8px 0 0 18px">${i.updates.map(u => `<li><b>${esc(u.state)}</b> <span class="muted">${esc(u.created_at.slice(0, 16).replace('T', ' '))}</span> — ${esc(u.message)}</li>`).join('')}</ul></div>`;
  fetch('/api/v1/public/status', {credentials: 'omit'}).then(r => r.json()).then(d => {
    $('stOverall').innerHTML = `<b>${esc(OVERALL[d.overall] || d.overall)}</b> <span class="muted">· checked ${esc((d.checked_at || '').slice(0, 19).replace('T', ' '))} UTC</span>`;
    $('stComponents').innerHTML = (d.components || []).map(c => `<div style="display:flex;justify-content:space-between;gap:12px;padding:6px 0;border-bottom:1px solid var(--line,#ddd)">
      <span>${esc(c.name)}<br><span class="muted" style="font-size:13px">${esc(c.detail)}</span></span><b>${esc(STATUS[c.status] || c.status)}</b></div>`).join('');
    $('stOpen').innerHTML = (d.open_incidents || []).length ? d.open_incidents.map(incident).join('') : '<p class="muted">No open incidents.</p>';
    $('stHistory').innerHTML = (d.history || []).length ? d.history.map(incident).join('') : `<p class="muted">No incidents in the last ${esc(d.history_days)} days.</p>`;
  }).catch(() => { $('stOverall').textContent = 'The status service could not be reached. If this continues, AMLPro may be unavailable.'; });
})();
