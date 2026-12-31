// AMLPro: MBAL dataset staging and preview (Super Admin, Control centre).
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const CHUNK = 24 * 1024 * 1024;
  const B = '/api/v1/admin/datasets/mbal';

  function show(text, kind) { const m = el('mbMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  function previewHtml(p) {
    const list = (rows, a, b) => rows.length ? '<div class="tablewrap"><table><thead><tr><th>' + a + '</th><th>' + b + '</th></tr></thead><tbody>' +
      rows.map(([k, v]) => `<tr><td>${e(k)}</td><td>${e(v)}</td></tr>`).join('') + '</tbody></table></div>' : '<p class="hint">None found.</p>';
    return `<p><b>${e(p.address_file || 'No address file found')}</b> · ${e(p.rows ?? 0)} rows · ${e(p.rows_with_entity ?? 0)} with an entity name · ` +
      `staged ${e(Math.round(p.staged_bytes / 1048576))} MB · ${e(Math.round(p.free_bytes / 1048576))} MB free</p>` +
      `<p class="hint">Columns: ${(p.columns || []).map(e).join(', ')}</p>` +
      (Object.keys(p.licence_or_readme || {}).length ? Object.entries(p.licence_or_readme).map(([n, t]) => `<details><summary>${e(n)}</summary><pre class="message" style="white-space:pre-wrap">${e(t)}</pre></details>`).join('')
        : '<div class="notice">No licence or readme file in the zip. Treat the data as permission-pending.</div>') +
      '<h3 style="font-size:13px">Networks</h3>' + list(p.networks || [], 'Network', 'Rows') +
      '<h3 style="font-size:13px">Categories</h3>' + list(p.categories || [], 'Category', 'Rows') +
      '<details><summary>Files in the zip</summary>' + list((p.files || []).map(f => [f.name, f.bytes]), 'File', 'Bytes') + '</details>' +
      `<p class="hint">${e(p.note)}</p>`;
  }

  async function upload() {
    const f = el('mbFile').files[0];
    if (!f) return show('Choose the zip file first.', 'error');
    const total = Math.ceil(f.size / CHUNK);
    el('mbUpload').disabled = true;
    try {
      for (let i = 0; i < total; i++) {
        show(`Uploading part ${i + 1} of ${total}…`, 'info');
        await api(`${B}/upload-chunk?index=${i}&total=${total}`, {method: 'POST', body: f.slice(i * CHUNK, (i + 1) * CHUNK),
          headers: {'Content-Type': 'application/octet-stream'}});
      }
      show('Upload complete. Press Preview.', 'success');
    } catch (err) { show(err.message, 'error'); }
    finally { el('mbUpload').disabled = false; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('mbUpload')) return;
    el('mbUpload').addEventListener('click', upload);
    el('mbKaggle').addEventListener('click', async () => {
      el('mbKaggle').disabled = true; show('Downloading from Kaggle on the server; this can take several minutes…', 'info');
      try { const r = await api(`${B}/fetch-kaggle`, {method: 'POST'}); show(`Fetched ${Math.round(r.staged_bytes / 1048576)} MB from Kaggle. Press Preview.`, 'success'); }
      catch (err) { show(err.message, 'error'); }
      finally { el('mbKaggle').disabled = false; }
    });
    el('mbPreview').addEventListener('click', async () => {
      el('mbPreview').disabled = true; show('Reading the file; 10 million rows take a minute or two…', 'info');
      try { el('mbOut').innerHTML = previewHtml(await api(`${B}/preview`)); show('Preview ready. Nothing has been imported.', 'success'); }
      catch (err) { show(err.message, 'error'); }
      finally { el('mbPreview').disabled = false; }
    });
    const stateLine = st => `Import: ${st.status} · ${Number(st.rows_done || 0).toLocaleString('en-IN')} rows done` +
      (st.error ? ' · error: ' + st.error : '') + (st.thread_running ? ' · running' : '');
    let pollTimer;
    const poll = async () => {
      clearTimeout(pollTimer);
      const user = signedInUser;
      if (user?.role !== 'super_admin') return;
      try {
        const st = await api(`${B}/import-status`);
        if (signedInUser !== user) return;
        el('mbState').textContent = stateLine(st);
        if (st.thread_running) pollTimer = setTimeout(poll, 10000);
      } catch { /* shown on next action */ }
    };
    el('mbImport').addEventListener('click', async () => {
      try { const r = await api(`${B}/import`, {method: 'POST'}); show(r.started ? `Import running from row ${r.resume_from_row}.` : 'The import is already running or finished.', 'success'); poll(); }
      catch (err) { show(err.message, 'error'); }
    });
    el('mbVerify').addEventListener('click', async () => {
      try { const v = await api(`${B}/verify`, {method: 'POST'}); show(v.passed ? 'Verification passed.' : 'Verification failed: ' + Object.entries(v.checks).filter(([, ok]) => !ok).map(([k]) => k).join(', '), v.passed ? 'success' : 'error'); }
      catch (err) { show(err.message, 'error'); }
    });
    el('mbFinalize').addEventListener('click', async () => {
      el('mbFinalize').disabled = true; show('Writing a backup and testing that it restores…', 'info');
      try { const f = await api(`${B}/finalize`, {method: 'POST'}); show(`Backup ${f.backup} restored cleanly; the zip was deleted.`, 'success'); }
      catch (err) { show(err.message, 'error'); }
      finally { el('mbFinalize').disabled = false; }
    });
    document.addEventListener('amlpro:workspace-ready', poll);
    document.addEventListener('amlpro:workspace-hidden', () => { clearTimeout(pollTimer); el('mbState').textContent = ''; });
    el('mbDelete').addEventListener('click', async () => {
      try { const r = await api(`${B}/staged`, {method: 'DELETE'}); show(r.deleted ? 'Staged file deleted.' : 'Nothing was staged.', 'success'); el('mbOut').innerHTML = ''; }
      catch (err) { show(err.message, 'error'); }
    });
  });
  globalThis.mbalUx = {previewHtml};
})();
