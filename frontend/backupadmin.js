// AMLPro Control centre: backups, restore drill and download (Super Admin; downloads need a recent MFA sign-in).
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const when = v => (v ? String(v).slice(0, 16).replace('T', ' ') + ' UTC' : '—');

  function drillHtml(d) {
    if (!d) return '<p class="hint">No restore drill yet. Use "Back up now" to create a backup and test that it restores.</p>';
    const rows = Object.entries(d.rows || {}).map(([k, v]) => `${e(k)} ${Number(v)}`).join(' · ');
    return `<p><b>Last restore drill:</b> <span class="badge ${d.passed ? 'b-ok' : 'b-bad'}">${d.passed ? 'Passed' : 'Failed'}</span> ` +
      `${e(d.backup)} · ${e(when(d.checked_at))}</p><p class="hint">Integrity ${e(d.integrity)} · audit chain ${d.audit_chain_valid ? 'valid' : 'not verified'} · ${rows}` +
      ((d.problems || []).length ? ` · problems: ${e(d.problems.join('; '))}` : '') + '</p>';
  }

  function listHtml(d) {
    const rows = (d.items || []).map(b => `<tr><td class="mono">${e(b.name)}</td><td>${e(when(b.created_at))}</td><td>${e(b.integrity || '—')}</td>` +
      `<td><a class="btn secondary sm" href="/api/v1/admin/backups/${encodeURIComponent(b.name)}/download" rel="noopener">Download</a></td></tr>`).join('');
    return `<div class="formrow"><button class="btn" type="button" id="bkNow">Back up now and test restore</button>` +
      `<span class="hint">Automatic: every ${e(d.interval_hours)} h, newest ${e(d.keep)} kept.</span></div>` +
      drillHtml(d.last_drill) +
      (rows ? `<div class="tablewrap"><table><thead><tr><th>Backup</th><th>Created</th><th>Integrity</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>` : '<p class="hint">No backups on the server yet.</p>') +
      `<p class="hint">${e(d.note)}</p>`;
  }

  async function load() {
    const box = el('ccBackupOps');
    if (!box) return;
    try { box.innerHTML = listHtml(await api('/api/v1/admin/backups')); }
    catch (err) { box.innerHTML = `<p class="hint">${e(err.message)}</p>`; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const box = el('ccBackupOps');
    if (!box) return;
    box.addEventListener('click', async ev => {
      const b = ev.target.closest('#bkNow');
      if (!b) return;
      b.disabled = true; b.textContent = 'Backing up and testing…';
      try {
        const r = await api('/api/v1/admin/backups', {method: 'POST'});
        if (typeof notify === 'function') notify(r.drill.passed ? `Backup ${r.backup} created; restore drill passed.` : `Backup created but the restore drill FAILED.`, r.drill.passed ? 'success' : 'error');
      } catch (err) { if (typeof notify === 'function') notify(err.message, 'error'); }
      load();
    });
    const onPage = () => { if ((location.hash || '').slice(1) === 'control' && typeof signedInUser !== 'undefined' && signedInUser && signedInUser.role === 'super_admin') load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.backupAdminUx = {drillHtml, listHtml};
}());
