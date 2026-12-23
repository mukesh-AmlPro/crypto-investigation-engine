(function () {
  'use strict';
  // Compare two JSON exports of one report (S8.19.11). The files go to the checker only and are not stored.
  const e = v => escapeHtml(v == null ? '' : String(v));
  const el = id => document.getElementById(id);
  const VERDICT = {authentic: 'Signed by AMLPro', unsigned_consistent: 'Not signed'};
  const TONE = {added: 'b-ok', removed: 'b-bad', changed: 'b-warn', reordered: ''};
  const words = s => String(s || '').replaceAll('_', ' ');

  function html(d) {
    const file = (name, x) => `<p>${name}: <span class="mono">${e(x.report_id)}</span> · ${e(x.generated_at)} · <span class="badge ${x.verdict === 'authentic' ? 'b-ok' : 'b-warn'}">${e(VERDICT[x.verdict] || x.verdict)}</span></p>`;
    return `<h3>${e(d.document_type)}: ${e(d.subject)}</h3>` + file('Earlier', d.earlier) + file('Later', d.later) +
      d.warnings.map(w => `<div class="ind on">⚠ ${e(w)}</div>`).join('') +
      (d.identical ? '<p><b>No differences in content.</b></p>' : `<p><b>${e(d.total_changes)} differences.</b> ${Object.entries(d.by_section).map(([k, v]) => `${e(words(k))} ${e(v)}`).join(' · ')}</p>` +
        '<div style="overflow-x:auto"><table><tr><th>Section</th><th>Item</th><th>Change</th><th>Before</th><th>After</th></tr>' +
        d.changes.map(c => `<tr><td>${e(words(c.section))}</td><td>${e(c.path)}</td><td><span class="badge ${TONE[c.change] || ''}">${e(c.change)}</span></td><td>${e(c.before)}</td><td>${e(c.after)}</td></tr>`).join('') + '</table></div>') +
      (d.truncated ? `<p class="hint">Only the first ${d.changes.length} differences are shown.</p>` : '') + `<p class="hint">${e(d.note)}</p>`;
  }
  async function read(input, name) {
    const f = input.files[0];
    if (!f) throw new Error(`Choose the ${name} report`);
    if (f.size > 5 * 1024 * 1024) throw new Error(`The ${name} report is larger than 5 MB`);
    try { return JSON.parse(await f.text()); } catch { throw new Error(`The ${name} file is not a JSON report. Export the report as JSON, not PDF.`); }
  }
  document.addEventListener('DOMContentLoaded', () => {
    const form = el('rcForm');
    if (!form) return;
    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const b = el('rcGo'), out = el('rcOut');
      b.disabled = true; out.textContent = 'Comparing…';
      try { out.innerHTML = html(await api('/api/v1/reports/compare', {method: 'POST', body: JSON.stringify({earlier: await read(el('rcEarlier'), 'earlier'), later: await read(el('rcLater'), 'later')})})); }
      catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { b.disabled = false; }
    });
  });
  globalThis.reportCompareUx = {html, read};
}());
