// AMLPro expiring evidence submission page (S1.12.03). The link secret stays in the URL fragment and is sent in a header.
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const token = decodeURIComponent((location.hash || '').slice(1));
  const API = '/api/v1/public/evidence-submissions';
  const head = () => ({'X-Submission-Token': token});
  function info(d) {
    $('subInfo').textContent = (d.instructions ? 'Instructions from the investigator: ' + d.instructions + ' · ' : '') +
      'Files you can still send: ' + d.files_remaining + ' · Link expires ' + String(d.expires_at).slice(0, 16).replace('T', ' ') + ' UTC';
    $('subCard').hidden = d.files_remaining < 1;
  }
  async function load() {
    if (!token) { $('subInfo').textContent = 'This link is incomplete. Open the full link the investigator sent you.'; return; }
    try {
      const r = await fetch(API, {credentials: 'omit', headers: head()});
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { $('subInfo').textContent = typeof d.detail === 'string' ? d.detail : 'This link is not valid.'; $('subCard').hidden = true; return; }
      info(d);
    } catch { $('subInfo').textContent = 'Could not reach AMLPro. Please try again.'; }
  }
  $('subForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const msg = $('subMsg'), btn = ev.submitter;
    const body = new FormData();
    body.append('file', $('sFile').files[0]);
    body.append('description', $('sDesc').value);
    body.append('consent', $('sConsent').checked ? 'true' : 'false');
    btn.disabled = true; msg.hidden = false; msg.className = 'msg'; msg.textContent = 'Uploading…';
    try {
      const r = await fetch(API, {method: 'POST', credentials: 'omit', headers: head(), body});
      const d = await r.json().catch(() => ({}));
      if (r.ok) { msg.className = 'msg ok'; msg.textContent = `${d.message} File fingerprint (SHA-256): ${d.sha256}`; $('subForm').reset(); load(); }
      else {
        msg.className = 'msg err';
        const det = d.detail;
        msg.textContent = typeof det === 'string' ? det : det && det.message ? det.message : Array.isArray(det) ? det.map(x => x.msg).join('; ') : 'The file could not be uploaded.';
      }
    } catch { msg.className = 'msg err'; msg.textContent = 'Could not reach AMLPro. Please try again.'; }
    finally { btn.disabled = false; }
  });
  load();
})();
