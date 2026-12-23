// AMLPro public measured-quality page (S11.8).
'use strict';
(function () {
  const el = document.getElementById('qFigures');
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const NAMES = {alert_delay_seconds: 'Time from an observed transfer to the alert', alert_false_positive_rate: 'Alerts judged false positive by analysts',
    evidence_integrity_pass_rate: 'Stored evidence files that passed their last integrity check'};
  const value = (k, f) => f.status ? `Not enough data yet (${esc(f.sample)} of ${esc(window.__min || 20)} needed)` :
    k === 'alert_delay_seconds' ? `median ${esc(f.median)} s, 95th percentile ${esc(f.p95)} s (${esc(f.sample)} alerts)` :
    `${esc((f.rate * 100).toFixed(1))}% (${esc(f.sample)})`;
  fetch('/api/v1/public/quality', {credentials: 'omit'}).then(r => r.json()).then(d => {
    window.__min = d.min_sample;
    if (!Object.keys(d.figures || {}).length) { el.innerHTML = '<p>The first verified quality summary will be published here once enough results have been measured.</p>'; return; }
    el.innerHTML = Object.entries(d.figures).map(([k, f]) => `<p><b>${esc(NAMES[k] || k)}</b><br>${value(k, f)}</p>`).join('') +
      `<p class="muted">${esc(d.note)}</p>`;
  }).catch(() => { el.textContent = 'Quality figures could not be loaded.'; });
})();
