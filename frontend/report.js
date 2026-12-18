// AMLPro public scam report page: one form, stored UNVERIFIED for Super Admin review.
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const SCAM_TYPES = ['investment / pig-butchering', 'phishing / wallet drainer', 'fake exchange or app', 'impersonation', 'romance',
                      'ransomware / extortion', 'address poisoning', 'rug pull', 'other'];
  $('rType').innerHTML += SCAM_TYPES.map(t => `<option>${esc(t)}</option>`).join('');
  fetch('/api/v1/public/networks', {credentials: 'omit'}).then(r => r.json()).then(d => {
    $('rNet').innerHTML += (d.items || []).map(n => `<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('');
  }).catch(() => {});
  $('reportForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const msg = $('reportMsg'), btn = ev.submitter;
    btn.disabled = true;
    try {
      const r = await fetch('/api/v1/public/scam-reports', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({network: $('rNet').value, address: $('rAddr').value.trim(), tx_hash: $('rTx').value.trim(), scam_type: $('rType').value,
          description: $('rDesc').value, evidence_urls: $('rEvidence').value, amount_lost: $('rAmount').value, contact: $('rContact').value, website: $('rWebsite').value,
          consent: $('rConsent').checked})});
      const d = await r.json().catch(() => ({}));
      msg.hidden = false;
      if (r.ok) {
        msg.className = 'msg ok';
        msg.textContent = `Report received. Reference ${d.reference}. ${d.message || ''}`;
        $('reportForm').reset();
      } else {
        msg.className = 'msg err';
        const det = d.detail;
        msg.textContent = typeof det === 'string' ? det : Array.isArray(det) ? det.map(x => x.msg).join('; ') : 'The report could not be sent.';
      }
    } catch { msg.hidden = false; msg.className = 'msg err'; msg.textContent = 'Could not reach AMLPro. Please try again.'; }
    finally { btn.disabled = false; }
  });
  // S9.12: safe-response checklist for people who think they were scammed.
  fetch('/api/v1/public/victim-guidance', {credentials: 'omit'}).then(r => r.json()).then(g => {
    const box = document.getElementById('victimGuidance');
    if (!box || !g || !Array.isArray(g.steps)) return;
    const h = document.createElement('h2'); h.textContent = g.title; box.append(h);
    const ol = document.createElement('ol'); ol.style.margin = '6px 0 8px 20px';
    g.steps.forEach(step => { const li = document.createElement('li'); const b = document.createElement('b'); b.textContent = step.title + ': ';
      li.append(b, document.createTextNode(step.text)); ol.append(li); });
    const p = document.createElement('p'); p.className = 'muted'; p.textContent = g.limits;
    box.append(ol, p); box.hidden = false;
  }).catch(() => {});
})();
