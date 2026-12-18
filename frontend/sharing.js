// AMLPro S10.13: STIX 2.1 sharing with approved groups (Address labels page).
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));

  function bodyHtml(d, isAdmin) {
    const groups = d.groups.map(g => `<option value="${e(g.id)}" data-max="${e(g.max_tlp)}">${e(g.name)} (up to TLP:${e(g.max_tlp.toUpperCase())})</option>`).join('');
    const tlp = d.tlp.map(t => `<option value="${e(t)}">TLP:${e(t.toUpperCase())}</option>`).join('');
    return (d.groups.length
      ? `<div class="formrow"><select class="field" id="shGroup" aria-label="Sharing group">${groups}</select><select class="field" id="shTlp" aria-label="TLP">${tlp}</select><button class="btn" type="button" id="shExport">Download STIX bundle</button></div>`
      : '<p class="hint">No approved sharing groups yet. The Super Admin approves a group before anything can be exported.</p>') +
      '<div class="formrow mt"><input class="field" type="file" id="shFile" accept=".json,application/json" aria-label="STIX bundle"><button class="btn secondary" type="button" id="shImport">Import for review</button></div>' +
      '<p class="hint">Imported indicators are marked UNVERIFIED and wait for Super Admin review; they change nothing until approved.</p>' +
      (isAdmin ? '<details class="mt"><summary class="hint">Approve a sharing group</summary><div class="formrow mt"><input class="field" id="shgName" placeholder="Group name" maxlength="120">' +
        `<input class="field" id="shgDesc" placeholder="Who is in it and why" maxlength="500" style="flex:1"><select class="field" id="shgTlp" aria-label="Widest TLP allowed">${tlp}</select>` +
        '<button class="btn secondary" type="button" id="shgSave">Approve group</button></div></details>' : '');
  }

  function show(text, kind) { const m = el('shMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  async function load() {
    if (!el('shBody')) return;
    try {
      const d = await api('/api/v1/intel/sharing/groups');
      const isAdmin = typeof signedInUser !== 'undefined' && signedInUser && signedInUser.role === 'super_admin';
      el('shBody').innerHTML = bodyHtml(d, isAdmin); bind();
    } catch (err) { el('shBody').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  function bind() {
    if (el('shExport')) el('shExport').addEventListener('click', async () => {
      const b = el('shExport'); b.disabled = true;
      try { const r = await api('/api/v1/intel/sharing/export', {method: 'POST', body: JSON.stringify({group_id: el('shGroup').value, tlp: el('shTlp').value})});
        const n = r.objects.filter(o => o.type === 'indicator').length;
        await download(`amlpro-stix-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify(r, null, 2), 'application/json', 'general_investigation_export', n);
        show(`Exported ${n} indicator(s).`, 'success'); }
      catch (err) { show(err.message, 'error'); }
      finally { b.disabled = false; }
    });
    el('shImport').addEventListener('click', async () => {
      const f = el('shFile').files[0];
      if (!f) return show('Choose a STIX bundle file first.', 'error');
      const fd = new FormData(); fd.append('file', f);
      try { const r = await api('/api/v1/intel/sharing/import', {method: 'POST', body: fd});
        show(`${r.pending_review} indicator(s) sent for review, ${r.skipped.length} skipped.`, 'success'); }
      catch (err) { show(err.message, 'error'); }
    });
    if (el('shgSave')) el('shgSave').addEventListener('click', async () => {
      try { await api('/api/v1/intel/sharing/groups', {method: 'POST', body: JSON.stringify({name: el('shgName').value.trim(), description: el('shgDesc').value.trim(), max_tlp: el('shgTlp').value})});
        show('Sharing group approved.', 'success'); load(); }
      catch (err) { show(err.message, 'error'); }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('shBody')) return;
    const onPage = () => { if ((location.hash || '').slice(1) === 'labels' && typeof signedInUser !== 'undefined' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.sharingUx = {bodyHtml};
})();
