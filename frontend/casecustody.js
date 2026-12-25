// AMLPro S8.12: what came into a case, was checked, read, left the platform or was taken back.
'use strict';
(function () {
  const e = s => escapeHtml(s), when = s => e(String(s || '').slice(0, 19).replace('T', ' ')) + ' UTC';
  globalThis.caseCustodyHtml = function (d, kind = '') {
    if (!d.events.length) return `<p>Nothing is recorded for this case yet.</p><ul class="hint">${d.limitations.map(x => `<li>${e(x)}</li>`).join('')}</ul>`;
    const shown = d.events.filter(x => !kind || x.kind === kind), names = Object.fromEntries(d.counts.map(c => [c.kind, c.name]));
    return `<div class="formrow"><label class="hint">Show <select class="field" id="cuKind"><option value="">Everything (${e(d.events.length)})</option>${d.counts.filter(c => c.count).map(c => `<option value="${e(c.kind)}"${c.kind === kind ? ' selected' : ''}>${e(c.name)} (${e(c.count)})</option>`).join('')}</select></label></div>` +
      (d.truncated ? `<p class="notice">Only the first ${e(d.limit)} entries are shown.</p>` : '') +
      `<div class="tablewrap">${table(['When', 'What', 'Who', 'Details', 'Audit hash'], shown.map(x => [when(x.at), `<b>${e(x.label)}</b><br><span class="hint">${e(names[x.kind] || x.kind)}</span>`, `${e(x.by || 'unknown')}${x.role ? `<br><span class="hint">${e(x.role)}</span>` : ''}`,
        (x.file ? `${e(x.file)}<br>` : '') + Object.entries(x.details).filter(([k]) => !k.endsWith('_id')).map(([k, v]) => `<span class="hint" style="word-break:break-all">${e(k.replaceAll('_', ' '))}: ${e(v)}</span>`).join('<br>'),
        `<span class="mono" title="${e(x.audit_entry_hash)}">${e(String(x.audit_entry_hash || '').slice(0, 12))}…</span>`]))}</div><ul class="hint">${d.limitations.map(x => `<li>${e(x)}</li>`).join('')}</ul>`;
  };
  document.addEventListener('DOMContentLoaded', () => {
    const files = $('evidenceFiles');
    if (!files) return;
    let held = null;
    files.closest('.card')?.insertAdjacentHTML('afterend', '<div class="card mt" id="caseCustodyCard"><div class="sectionhead"><div><h3 style="font-size:14px">Chain of custody</h3><small>What came in, was checked, was read and left, from the audit log</small></div>' +
      '<button class="btn secondary" type="button" id="cuBtn">Show</button></div><div id="cuOut" aria-live="polite"></div></div>');
    const before = openCase;
    openCase = async function (id) { held = null; $('cuOut').innerHTML = ''; return before(id); };
    $('cuOut').addEventListener('change', ev => { if (ev.target.id === 'cuKind' && held) { const kind = ev.target.value; $('cuOut').innerHTML = globalThis.caseCustodyHtml(held, kind); $('cuKind').focus(); } });
    $('cuBtn').addEventListener('click', async () => {
      const id = selectedCaseId, button = $('cuBtn');
      if (!id) return;
      button.disabled = true;
      try { const d = await api(`/api/v1/cases/${encodeURIComponent(id)}/custody`); if (selectedCaseId === id) { held = d; $('cuOut').innerHTML = globalThis.caseCustodyHtml(d); } }
      catch (err) { $('cuOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { button.disabled = false; }
    });
  });
})();
