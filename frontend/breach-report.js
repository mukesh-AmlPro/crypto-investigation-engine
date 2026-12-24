// AMLPro S8.9.02: risk policy breach report (Screening page). The server reads saved records, checks the plan and audits each file.
'use strict';
(function () {
  const e = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const el = id => document.getElementById(id);
  const when = t => e(String(t || '').slice(0, 16).replace('T', ' ')) + ' UTC';
  const list = xs => '<ul style="margin:4px 0;padding-left:18px">' + xs.map(x => `<li>${x}</li>`).join('') + '</ul>';

  function item(b) {
    const d = b.decision;
    const version = [b.rule_version ? 'version ' + b.rule_version : '', b.version_note ? '(' + b.version_note + ')' : ''].filter(Boolean).join(' ');
    return '<li style="border-top:1px solid var(--line);padding:8px 0;overflow-wrap:anywhere">' +
      `<span class="badge ${b.open ? 'b-warn' : ''}">${b.open ? 'Open: ' + e(b.open_reason) : 'Closed'}</span> <b>${e(b.rule)}</b> <span class="hint">${e(b.kind_label)}${version ? ' · ' + e(version) : ''} · ${when(b.happened_at)}</span>` +
      `<div>${e(b.network)} <span class="mono">${e(b.address)}</span>${b.customer ? ' · ' + e(b.customer) : ''}${b.tx_hash ? ` · transaction <span class="mono">${e(b.tx_hash)}</span>` : ''}</div>` +
      list(b.evidence.map(e)) + `<div>${d ? `Decided: ${e(d.decision)}, by ${e(d.by)}, ${when(d.at)}${d.reason ? '. ' + e(d.reason) : ''}` : 'No decision recorded'}</div>` +
      `<div class="hint">Record: ${e(b.record)}</div></li>`;
  }
  function html(r) {
    return `<p><b>${e(r.statement)}</b></p>` + (r.missing.length ? '<h3>Missing or not tested</h3>' + list(r.missing.map(e)) : '') +
      (r.breaches.length ? '<ul style="list-style:none;margin:0;padding:0">' + r.breaches.map(item).join('') + '</ul>' : '') +
      (r.shown < r.total ? `<p class="hint">Showing ${Number(r.shown)} of ${Number(r.total)}, open ones first. The JSON and CSV files hold all of them.</p>` : '') +
      '<details><summary>What was looked at, and the limits of this report</summary>' + list(r.looked_at.map(x => `${Number(x.count)} ${e(x.what)}`)) + list(r.limitations.map(e)) + '</details>';
  }
  function path(from, to, format) {
    if (![from, to].every(d => /^\d{4}-\d{2}-\d{2}$/.test(d || '')) || from > to) return null;
    return `/api/v1/breach-report${format ? '/export' : ''}?from=${from}&to=${to}${format ? '&format=' + format : ''}`;
  }
  function say(text, kind) { const m = el('brMsg'); m.textContent = text; m.className = 'message ' + (text ? kind : 'hidden'); }
  let request = 0;
  async function run(button, format) {
    const from = el('brFrom').value, to = el('brTo').value, url = path(from, to, format), mine = ++request;
    if (!url) { say('Choose a start day on or before the end day.', 'error'); return; }
    button.disabled = true; say('', '');
    try {
      if (format) { await downloadGet(url, `amlpro-breach-report-${from}-${to}.${format}`); say('File downloaded. The download is recorded in the audit log.', 'success'); }
      else { el('brOut').innerHTML = ''; const r = await api(url); if (mine === request) el('brOut').innerHTML = html(r); }
    } catch (err) { say(format ? err.message : 'The report could not be made, so do not read this as no breach. ' + err.message, 'error'); }
    finally { button.disabled = false; }
  }
  if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', () => {
    if (!el('brForm')) return;
    const day = d => d.toISOString().slice(0, 10), now = new Date();
    el('brTo').value = day(now); el('brFrom').value = day(new Date(now - 29 * 864e5));
    el('brForm').addEventListener('submit', ev => { ev.preventDefault(); run(ev.submitter || ev.target.querySelector('[type="submit"]')); });
    el('brForm').addEventListener('click', ev => { const b = ev.target.closest('[data-breach-file]'); if (b) run(b, b.dataset.breachFile); });
  });
  globalThis.breachReportUi = {html, path};
})();
