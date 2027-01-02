// AMLPro S10.14: public scam reports connected by the same wallet, transaction or cited website, for the Super Admin.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const KIND = {wallet: 'Same wallet', transaction: 'Same transaction', website: 'Same website cited'};
  const status = r => r.status === 'accepted' ? '<span class="badge b-ok">ACCEPTED</span>' : '<span class="badge b-warn">UNVERIFIED</span>';
  const linkText = l => `${e(KIND[l.kind] || l.kind)}: <span class="mono" style="overflow-wrap:anywhere">${e(l.value)}</span>${l.network ? ` <span class="hint">(${e(l.network)})</span>` : ''} <span class="hint">in ${e(l.reports.join(', '))}</span>`;
  const reportRow = r => `<li><span class="mono">${e(r.id)}</span> ${status(r)} ${e(r.scam_type)}, ${e(r.network)} <span class="mono" style="overflow-wrap:anywhere">${e(r.address)}</span>` +
    `${r.tx_hash ? `<br><span class="hint">Transaction <span class="mono" style="overflow-wrap:anywhere">${e(r.tx_hash)}</span></span>` : ''}` +
    `<br><span class="hint">Received ${e(fmtTime(r.created_at))}${r.label_id ? '. A label was made from it.' : ''}</span></li>`;
  const group = (g, i) => `<div class="card mt" style="padding:12px"><b>Group ${i + 1}: ${e(g.reports.length)} reports</b> <span class="hint">${e(g.accepted)} accepted, ${e(g.unverified)} unverified, ${e(fmtTime(g.first_reported))} to ${e(fmtTime(g.last_reported))}</span>` +
    (g.checked_only ? '<p class="hint">Every report in this group was checked and accepted by a person.</p>' : '<p class="hint">This group includes UNVERIFIED reports: claims nobody has checked yet.</p>') +
    `<p style="margin:6px 0 2px">Why they are connected</p><ul>${g.links.map(l => `<li>${linkText(l)}</li>`).join('')}</ul>` +
    `<p style="margin:6px 0 2px">Reports</p><ul>${g.reports.map(reportRow).join('')}</ul></div>`;
  const html = d => {
    const scope = d.complete ? `All ${e(d.reports_total)} accepted and unverified reports were read.` : `Only the newest ${e(d.reports_read)} of ${e(d.reports_total)} accepted and unverified reports were read; older connections can be missing.`;
    const shown = d.groups_found > d.groups_shown ? ` ${e(d.groups_shown)} of ${e(d.groups_found)} groups are shown.` : '';
    const body = d.groups.length ? d.groups.map(group).join('') : '<p>No two reports share a wallet, a transaction or a cited website. That does not mean the reports are unrelated.</p>';
    return `${body}<p class="hint">${scope}${shown}</p><p class="hint">${e(d.note)}</p>`;
  };
  globalThis.scamLinksUi = {html};
  document.addEventListener('DOMContentLoaded', () => {
    const card = $('srCard');
    if (!card) return;
    card.insertAdjacentHTML('beforeend', '<h3 class="mt" style="font-size:14px">Connected reports</h3><p class="hint">Reports that name the same wallet or transaction, or cite the same website.</p>' +
      '<button class="btn secondary sm" type="button" id="srLinksBtn">Show connected reports</button><div id="srLinksOut" aria-live="polite"></div>');
    $('srLinksBtn').addEventListener('click', async () => {
      if (!signedInUser || signedInUser.role !== 'super_admin') return;
      const out = $('srLinksOut');
      out.innerHTML = '<p class="hint">Loading…</p>';
      try { out.innerHTML = html(await api('/api/v1/admin/scam-reports/connections')); } catch (err) { out.innerHTML = `<div class="message error">The connections could not be loaded. ${e(err.message)}</div>`; }
    });
  });
})();
