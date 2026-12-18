// AMLPro public 'report incorrect attribution' page (S12.11): reviewed by a person; nothing changes automatically.
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const REASONS = ['this is my own wallet', 'the address belongs to someone else', 'the category is wrong', 'the information is outdated', 'other'];
  $('cReason').innerHTML += REASONS.map(t => `<option>${esc(t)}</option>`).join('');
  fetch('/api/v1/public/networks', {credentials: 'omit'}).then(r => r.json()).then(d => {
    $('cNet').innerHTML += (d.items || []).map(n => `<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('');
  }).catch(() => {});
  $('corrForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const msg = $('corrMsg'), btn = ev.submitter;
    btn.disabled = true;
    try {
      const r = await fetch('/api/v1/public/attribution-corrections', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({network: $('cNet').value, address: $('cAddr').value.trim(), shown_label: $('cLabel').value.trim(), reason: $('cReason').value,
          explanation: $('cExplain').value, evidence_urls: $('cEvidence').value, contact: $('cContact').value, website: $('cWebsite').value,
          consent: $('cConsent').checked})});
      const d = await r.json().catch(() => ({}));
      msg.hidden = false;
      if (r.ok) { msg.className = 'msg ok'; msg.textContent = `Report received. Reference ${d.reference}. ${d.message || ''}`; $('corrForm').reset(); }
      else {
        msg.className = 'msg err';
        const det = d.detail;
        msg.textContent = typeof det === 'string' ? det : Array.isArray(det) ? det.map(x => x.msg).join('; ') : 'The report could not be sent.';
      }
    } catch { msg.hidden = false; msg.className = 'msg err'; msg.textContent = 'Could not reach AMLPro. Please try again.'; }
    finally { btn.disabled = false; }
  });
})();
