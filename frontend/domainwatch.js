// AMLPro S10.9 / S10.15.02: watched domains and their change timeline (OSINT page).
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const val = v => typeof v === 'string' ? v : JSON.stringify(v);

  function listHtml(items) {
    if (!items.length) return '<p class="hint">No watched domains yet.</p>';
    return '<div class="tablewrap"><table><thead><tr><th>Domain</th><th>Note</th><th>Last checked</th><th></th></tr></thead><tbody>' +
      items.map(w => `<tr><td class="mono">${e(w.domain)}</td><td>${e(w.note)}</td><td>${e(w.last_checked_at || 'not yet')}</td>` +
        `<td class="formrow"><button class="btn secondary sm" type="button" data-dw="timeline" data-id="${e(w.id)}">Timeline</button>` +
        `<button class="btn secondary sm" type="button" data-dw="remove" data-id="${e(w.id)}">Stop watching</button></td></tr>`).join('') + '</tbody></table></div>';
  }

  function timelineHtml(t) {
    const rows = t.events.flatMap(ev => ev.changes.map(c => [ev.at, ev.kind, c.field, c.before, c.after]));
    if (!rows.length) return `<p class="hint">${e(t.domain)}: no check has run yet.</p>`;
    return `<h3 style="font-size:13px">${e(t.domain)} timeline</h3><div class="tablewrap"><table><thead><tr><th>Time</th><th>Event</th><th>Field</th><th>Before</th><th>After</th></tr></thead><tbody>` +
      rows.map(r => `<tr><td>${e(r[0])}</td><td>${e(r[1])}</td><td>${e(r[2])}</td><td class="mono">${e(r[3] === null ? '' : val(r[3]))}</td><td class="mono">${e(val(r[4]))}</td></tr>`).join('') +
      `</tbody></table></div><p class="hint">${e(t.note)}</p>`;
  }

  function show(text, kind) { const m = el('dwMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  async function load() {
    try { el('dwList').innerHTML = listHtml((await api('/api/v1/osint/domain-watches')).items); }
    catch (err) { el('dwList').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('dwForm')) return;
    el('dwForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      try { const r = await api('/api/v1/osint/domain-watches', {method: 'POST', body: JSON.stringify({domain: el('dwDomain').value.trim(), note: el('dwNote').value.trim()})});
        show(`Watching ${r.domain}. ${r.note}`, 'success'); el('dwDomain').value = ''; load(); }
      catch (err) { show(err.message, 'error'); }
    });
    el('dwList').addEventListener('click', async ev => {
      const b = ev.target && ev.target.closest ? ev.target.closest('[data-dw]') : null;
      if (!b) return;
      try {
        if (b.dataset.dw === 'timeline') el('dwTimeline').innerHTML = timelineHtml(await api(`/api/v1/osint/domain-watches/${encodeURIComponent(b.dataset.id)}/timeline`));
        else { await api(`/api/v1/osint/domain-watches/${encodeURIComponent(b.dataset.id)}`, {method: 'DELETE'}); el('dwTimeline').innerHTML = ''; load(); }
      } catch (err) { show(err.message, 'error'); }
    });
    const onPage = () => { if ((location.hash || '').slice(1) === 'osint' && typeof signedInUser !== 'undefined' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.domainWatchUx = {listHtml, timelineHtml};
})();
