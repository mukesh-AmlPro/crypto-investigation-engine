// AMLPro S13.5: public totals of the reports, and a message about an earlier report.
'use strict';
(function () {
  const $ = id => document.getElementById(id), KEYS = ['received', 'checked', 'accepted', 'refused', 'waiting', 'corrections_received', 'corrections_accepted'];
  globalThis.reportTotalsText = d => KEYS.every(k => Number.isSafeInteger(d[k]) && d[k] >= 0) ? `Reports so far: ${d.received} received, ${d.checked} checked by a person (${d.accepted} accepted, ${d.refused} refused), ${d.waiting} waiting. Messages about earlier reports: ${d.corrections_received} received, ${d.corrections_accepted} accepted.` : '';
  if (!$('fixForm')) return;
  fetch('/api/v1/public/scam-reports/totals', {credentials: 'omit'}).then(r => { if (!r.ok) throw new Error(); return r.json(); }).then(d => { const t = globalThis.reportTotalsText(d); if (t) { $('reportTotals').textContent = t; $('reportTotals').hidden = false; } }).catch(() => {});
  $('fixForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const msg = $('fixMsg'), button = $('fixForm').querySelector('button');
    button.disabled = true;
    try {
      const r = await fetch('/api/v1/public/scam-reports/corrections', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({reference: $('fixRef').value, wish: $('fixWish').value, explanation: $('fixText').value, contact: $('fixContact').value, website: $('fixWebsite').value, consent: $('fixConsent').checked})});
      const d = await r.json().catch(() => ({})), why = d.detail;
      msg.className = r.ok ? 'msg ok' : 'msg err';
      msg.textContent = r.ok ? d.message : typeof why === 'string' ? why : Array.isArray(why) ? why.map(x => String(x.msg).replace(/^Value error, /, '')).join('; ') : 'The message could not be sent.';
      if (r.ok) $('fixForm').reset();
    } catch { msg.className = 'msg err'; msg.textContent = 'Could not reach AMLPro. Please try again.'; }
    finally { msg.hidden = false; button.disabled = false; }
  });
})();
