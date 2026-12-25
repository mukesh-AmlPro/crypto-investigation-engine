// AMLPro S1.14: evidence files by retention state. Deleting uses the existing route of the case, which decides again.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  function retentionHtml(d) {
    const tabs = Object.entries(d.states).map(([k, label]) => `<button class="btn secondary sm" type="button" data-retention-state="${e(k)}" aria-pressed="${k === d.state}">${e(label)} (${e(d.counts[k])})</button>`).join('');
    const state = f => f.deleted_at ? `Deleted ${e(fmtTime(f.deleted_at))} by ${e(f.deleted_by)}. The record stays.` : f.file_hold || f.case_hold ? `Blocked by the legal hold on the ${f.file_hold ? 'file' : 'case'}.` : d.state === 'due' ? `Retention ended ${e(fmtTime(f.retention_until))}` : `Kept until ${e(fmtTime(f.retention_until))}`;
    return `<div class="formrow" role="group" aria-label="Retention state">${tabs}</div>` + (d.items.length ? `<div class="tablewrap mt">${table(['File', 'Case', 'State', ''], d.items.map(f => [`${e(f.original_filename)}<br><span class="hint">${e(fmtBytes(f.size_bytes))}, uploaded ${e(fmtTime(f.uploaded_at))} by ${e(f.uploaded_by)}</span><br><span class="hint mono" style="overflow-wrap:anywhere">SHA-256 ${e(f.sha256)}</span>`,
      `<button class="link" type="button" data-retention-case="${e(f.case_id)}">${e(f.case_title)}</button><br><span class="hint">${e(String(f.case_status).replace(/_/g, ' '))}</span>`, state(f),
      d.state === 'due' && !f.deleted_at && !f.file_hold && !f.case_hold ? `<button class="btn secondary sm" type="button" data-retention-delete="${e(f.id)}" data-case="${e(f.case_id)}" aria-label="Delete the file ${e(f.original_filename)} for good">Delete file</button>` : '']))}</div>` : '<p class="mt">No file in this state.</p>') +
      (d.offset || d.counts[d.state] > d.offset + d.items.length ? `<div class="formrow mt"><button class="btn secondary sm" type="button" data-retention-page="${Math.max(0, d.offset - d.limit)}"${d.offset ? '' : ' disabled'}>Earlier</button><span class="hint">${e(d.items.length ? d.offset + 1 : 0)} to ${e(d.offset + d.items.length)} of ${e(d.counts[d.state])}</span><button class="btn secondary sm" type="button" data-retention-page="${d.offset + d.limit}"${d.counts[d.state] > d.offset + d.items.length ? '' : ' disabled'}>Later</button></div>` : '') +
      `<p class="hint">New files are kept for ${e(d.retention_days)} days. ${e(d.note)}</p>`;
  }
  const question = f => `Delete "${f.original_filename}" from the case "${f.case_title}" for good?\n\nThe encrypted file is removed and cannot be restored here. Its name, size, hash and history stay in the case.`;
  globalThis.retentionUi = {retentionHtml, question};

  document.addEventListener('DOMContentLoaded', () => {
    if (!$('erCard')) return;
    let shown = null, ticket = 0;
    async function load(state, offset) {
      const mine = ++ticket;
      try { const d = await api(`/api/v1/admin/evidence-retention?state=${encodeURIComponent(state)}&offset=${Number(offset) || 0}`); if (mine === ticket) { shown = d; $('erOut').innerHTML = retentionHtml(d); } }
      catch (err) { if (mine === ticket) $('erOut').innerHTML = `<div class="message error">The files could not be loaded, so their state is unknown. ${e(err.message)}</div>`; }
    }
    const reload = () => load(shown ? shown.state : 'due', shown ? shown.offset : 0);
    globalThis.loadEvidenceRetention = reload;
    $('ccRefresh').addEventListener('click', reload);
    $('erCard').addEventListener('click', async ev => {
      const tab = ev.target.closest('[data-retention-state]'), turn = ev.target.closest('[data-retention-page]'), open = ev.target.closest('[data-retention-case]'), del = ev.target.closest('[data-retention-delete]');
      if (tab) return load(tab.dataset.retentionState, 0);
      if (turn) return load(shown.state, turn.dataset.retentionPage);
      if (open) { location.hash = '#cases'; return openCase(open.dataset.retentionCase); }
      const f = del && shown.items.find(x => x.id === del.dataset.retentionDelete);
      if (!f || !confirm(question(f))) return;
      del.disabled = true;
      try { await api(`/api/v1/cases/${encodeURIComponent(f.case_id)}/evidence/files/${encodeURIComponent(f.id)}`, {method: 'DELETE'}); msg($('erMsg'), `"${f.original_filename}" was deleted. Its record and hash stay in the case.`, 'success'); }
      catch (err) { msg($('erMsg'), evidenceDeletionError(err) + (err.status === 409 || err.status === 410 ? ' The list was read again.' : ''), 'error'); }
      reload();
    });
  });
})();
