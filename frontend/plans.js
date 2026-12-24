// AMLPro public plans page (S12.19.01): live limits, same tools on every plan, no checkout.
'use strict';
(function () {
  const box = document.getElementById('plansBox');
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  fetch('/api/v1/public/plans', {credentials: 'omit'}).then(r => r.json()).then(d => {
    box.innerHTML = '<div class="grid g2">' + d.plans.map(p => `<div class="card"><h2>${esc(p.name)}</h2>` +
      `<p><b>${esc(p.monthly_wallet_searches)}</b> wallet searches and <b>${esc(p.monthly_transaction_searches)}</b> transaction searches a month</p>` +
      `<ul style="margin:0 0 0 18px">${p.includes.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>`).join('') + '</div>' +
      `<p class="muted" style="margin-top:12px">${esc(d.note)}</p><p><a class="btn" href="/dashboard/#signup">Request early access</a></p>`;
  }).catch(() => { box.textContent = 'Plan details could not be loaded.'; });
})();
