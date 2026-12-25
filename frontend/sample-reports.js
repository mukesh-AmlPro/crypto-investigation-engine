// AMLPro S12.17.06: the list of sample reports. The files are built by scripts/build_sample_reports.py.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const KIND = {pdf: 'Case report (PDF)', html: 'Case report to search and sort (HTML)', json: 'Case report as data (JSON)', txt: 'Plain summary for a client (text)'};
  const safe = f => /^[a-z0-9-]+\.(pdf|html|json|txt)$/.test(f);
  globalThis.sampleReportsHtml = d => d.samples.map(s => `<section class="card"><h2 style="margin-top:0;border:0">${e(s.title)}</h2><p>${e(s.summary)}</p><ul>${s.files.filter(f => safe(f.file)).map(f =>
    `<li><a href="/dashboard/samples/${e(f.file)}" download>${e(KIND[f.kind] || f.kind)}</a> <span class="muted">${e(Math.max(1, Math.round(f.bytes / 1024)))} KB</span></li>`).join('')}</ul></section>`).join('') + `<p class="muted">Built on ${e(d.built_on)}. ${e(d.notice)}.</p>`;
  const box = document.getElementById('srOutPublic');
  if (box) fetch('/dashboard/samples/index.json', {credentials: 'omit'}).then(r => { if (!r.ok) throw new Error(); return r.json(); }).then(d => { box.innerHTML = globalThis.sampleReportsHtml(d); })
    .catch(() => { box.textContent = 'The samples could not be loaded. Try again later.'; });
})();
