// AMLPro: create, list and revoke read-only share links (Saved investigations page).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let shareFor = null;

  async function loadShares() {
    try {
      const d = await api('/api/v1/shares');
      $('shareTable').innerHTML = table(['Link', 'Investigation', 'Created by', 'Expires', 'Password', 'Views', 'Status', ''], d.items.map(s => [
        `<span class="mono">${e(s.id)}</span>`, e(s.title || s.investigation_id), e(s.owner_name), e(fmtTime(s.expires_at)),
        s.password_protected ? 'Yes' : 'No', e(s.view_count) + (s.last_viewed_at ? `<br><span class="hint">last ${e(fmtTime(s.last_viewed_at))}</span>` : ''),
        s.active ? '<span class="tag live">active</span>' : `<span class="tag plan">${s.revoked_at ? 'revoked' : 'expired'}</span>`,
        s.active ? `<button class="btn secondary" type="button" data-revoke-share="${e(s.id)}">Revoke</button>` : '']));
    } catch (err) { $('shareTable').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function create(ev) {
    ev.preventDefault();
    if (!shareFor) return;
    try {
      const body = {investigation_id: shareFor, expires_in_hours: Number($('shareExpiry').value), include_notes: $('shareNotes').checked};
      if ($('sharePassword').value) body.password = $('sharePassword').value;
      const r = await api('/api/v1/shares', {method: 'POST', body: JSON.stringify(body)});
      const url = location.origin + r.path;
      $('shareResult').innerHTML = `<div class="message success">${e(r.notice)}<br><input class="field mono" id="shareUrl" readonly value="${e(url)}" style="width:100%;margin-top:8px">` +
        `<div class="formrow mt"><button class="btn secondary" type="button" id="shareCopy">Copy link</button></div></div>`;
      $('shareCopy').addEventListener('click', async () => {
        try { await navigator.clipboard.writeText(url); notify('Link copied', 'success'); } catch { $('shareUrl').select(); }
      });
      $('sharePassword').value = '';
      loadShares();
    } catch (err) { $('shareResult').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('invDetail').addEventListener('click', ev => {
      const b = ev.target.closest('[data-invshare]'); if (!b) return;
      shareFor = b.dataset.invshare; $('shareFor').textContent = `${b.dataset.title} (${shareFor})`;
      $('shareResult').innerHTML = ''; $('shareBox').classList.remove('hidden'); $('shareBox').scrollIntoView({behavior: 'smooth'});
    });
    $('shareForm').addEventListener('submit', create);
    $('shareRefresh').addEventListener('click', loadShares);
    $('shareTable').addEventListener('click', async ev => {
      const b = ev.target.closest('[data-revoke-share]'); if (!b) return;
      if (!confirm('Revoke this link? Anyone holding it will lose access immediately.')) return;
      try { await api('/api/v1/shares/' + encodeURIComponent(b.dataset.revokeShare), {method: 'DELETE'}); loadShares(); }
      catch (err) { notify(err.message, 'error'); }
    });
    const onPage = () => { if ((location.hash || '').slice(1) === 'investigations' && signedInUser) loadShares(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
})();
