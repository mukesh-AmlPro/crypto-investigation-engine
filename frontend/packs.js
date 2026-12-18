// AMLPro S10.15.01: versioned attribution packs (Address labels page). Super Admin publishes; everyone reads.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));

  function bodyHtml(d, isAdmin) {
    const table = d.versions.length
      ? '<div class="tablewrap"><table><thead><tr><th>Source</th><th>Version</th><th>Rows</th><th>Added</th><th>Removed</th><th>SHA-256</th><th>Published</th></tr></thead><tbody>' +
        d.versions.map(v => `<tr><td>${e(v.source)}</td><td>${e(v.version)}</td><td>${e(v.rows)}</td><td>${e(v.added)}</td><td>${e(v.removed)}</td>` +
          `<td class="mono" title="${e(v.sha256)}">${e(v.sha256.slice(0, 16))}…</td><td>${e(v.published_at.slice(0, 10))} · ${e(v.published_by)}</td></tr>`).join('') + '</tbody></table></div>'
      : '<p class="hint">No pack versions published yet.</p>';
    const form = isAdmin && d.sources.length
      ? `<div class="formrow mt"><select class="field" id="apSource" aria-label="Source">${d.sources.map(s => `<option value="${e(s.source)}">${e(s.source)} (${e(s.labels)})</option>`).join('')}</select>` +
        '<input class="field" id="apNote" placeholder="Note (optional)" maxlength="500" style="flex:1"><button class="btn secondary" type="button" id="apPublish">Publish version</button></div>'
      : '';
    return table + form + `<p class="hint">${e(d.note)}</p>`;
  }

  function show(text, kind) { const m = el('apMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  async function load() {
    try {
      const isAdmin = typeof signedInUser !== 'undefined' && signedInUser && signedInUser.role === 'super_admin';
      el('apBody').innerHTML = bodyHtml(await api('/api/v1/intel/attribution-packs'), isAdmin);
      if (el('apPublish')) el('apPublish').addEventListener('click', async () => {
        el('apPublish').disabled = true;
        try { const v = await api('/api/v1/intel/attribution-packs', {method: 'POST', body: JSON.stringify({source: el('apSource').value, note: el('apNote').value})});
          show(v.unchanged ? `No change since version ${v.version}.` : `Published version ${v.version}: ${v.added} added, ${v.removed} removed.`, 'success'); load(); }
        catch (err) { show(err.message, 'error'); el('apPublish').disabled = false; }
      });
    } catch (err) { el('apBody').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('apBody')) return;
    const onPage = () => { if ((location.hash || '').slice(1) === 'labels' && typeof signedInUser !== 'undefined' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.packsUx = {bodyHtml};
})();
