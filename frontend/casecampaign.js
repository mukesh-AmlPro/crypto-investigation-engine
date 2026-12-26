// AMLPro S8.11.01: cases that record the same wallet, transaction or website as the open case.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const many = (n, one, more) => `${e(n)} ${n === 1 ? one : more || one + 's'}`;
  const value = s => s.kind === 'wallet' ? addrLink(s.network, s.value, s.value) : s.kind === 'transaction' && s.network ? txLink(s.network, s.value) : `<span class="mono">${e(s.value)}</span>`;
  const rows = (items, title) => items.map(s => [`${e(s.kind)}${s.network ? '<br><span class="hint">' + e(netName(s.network)) + '</span>' : ''}`, value(s) + (s.service ? `<br><span class="hint">${e(s.service)}</span>` : ''),
    s.cases.map(c => `${e(title[c.id] || c.id)} <span class="hint">(${e(c.recorded_as.join(', '))})</span>`).join('<br>')]);

  // S7.15.07: recorded facts side by side. No score; a missing record is never shown as a difference.
  const listed = v => v.length ? v.map(e).join(', ') : '<span class="hint">not recorded</span>';
  const facts = (f, title) => !f ? '' : `<h4 class="mt">What the records have in common</h4>` + (f.common.length ? `<div class="tablewrap">${table(['Kind', 'Value', 'In how many cases'], f.common.map(c => [e(c.kind), c.kind === 'network' ? e(netName(c.value)) : e(c.value),
      `${e(c.cases)} of the ${e(c.recorded_in)} that record one`]))}</div>` + (f.common_count > f.common.length ? `<p class="hint">${e(f.common_count - f.common.length)} more are not shown.</p>` : '') : '<p>No network, asset, website or kind of incident is the same in two cases.</p>') +
    `<h4 class="mt">Case by case</h4><div class="tablewrap">${table(['Case', 'Losses dated', 'Amounts, lowest to highest', 'Networks', 'Websites', 'Kind of incident'], f.cases.map(c => [e(title[c.id] || c.id),
      c.first_loss_on ? e(c.first_loss_on) + (c.last_loss_on === c.first_loss_on ? '' : ' to ' + e(c.last_loss_on)) : '<span class="hint">not recorded</span>',
      (c.amounts.map(a => `${e(a.lowest)}${a.highest === a.lowest ? '' : ' to ' + e(a.highest)} ${e(a.asset)} <span class="hint">(${many(a.entries, 'loss', 'losses')})</span>`).join('<br>') || '<span class="hint">not recorded</span>') + (c.losses_without_amount ? `<br><span class="hint">${e(c.losses_without_amount)} without an amount</span>` : ''),
      c.network.length ? c.network.map(x => e(netName(x))).join(', ') : listed([]), listed(c.website), listed(c.kind_of_incident)]))}</div><p class="hint">${e(f.rule)}</p>`;

  // S10.15: official filings that name a wallet of these cases, and their websites on the bundled phishing list.
  const safeUrl = u => /^https:\/\//i.test(String(u || '')) ? e(u) : '';
  const recorded = (cs, title) => cs.map(c => `${e(title[c.id] || c.id)} <span class="hint">(${e(c.recorded_as.join(', '))})</span>`).join('<br>');
  const records = (r, title) => {
    if (!r) return '';
    const checked = `${many(r.checked.wallets, 'wallet')} and ${many(r.checked.websites, 'website')} of these cases were compared.`;
    const filings = r.filings.map(f => `<div class="mt"><b>${safeUrl(f.url) ? `<a href="${safeUrl(f.url)}" target="_blank" rel="noopener noreferrer">${e(f.title)}</a>` : e(f.title)}</b>` +
      `<br><span class="hint">${e(f.authority)}${f.date ? ', ' + e(f.date) : ''}. ${e(f.stage)} The filing names ${many(f.wallets_in_filing, 'wallet')} in AMLPro's list.</span>` +
      `<div class="tablewrap">${table(['Wallet', 'Where in the filing', 'Cases'], f.wallets.map(w => [addrLink(w.network, w.address, w.address) + `<br><span class="hint">${e(netName(w.network))}</span>`,
        e(w.where || w.label || 'not stated'), recorded(w.cases, title)]))}</div></div>`).join('');
    const sites = r.phishing_sites.length ? `<div class="tablewrap">${table(['Website', 'On the list as', 'Cases'], r.phishing_sites.map(s => [`<span class="mono">${e(s.host)}</span>`, `<span class="mono">${e(s.matched)}</span>`, recorded(s.cases, title)]))}</div>` : '';
    const list = r.phishing_list;
    return `<h4 class="mt">Official filings and phishing list</h4><p class="hint">${checked}</p>` +
      (r.filings.length ? filings + (r.filing_count > r.filings.length ? `<p class="hint">${e(r.filing_count - r.filings.length)} more filings are not shown.</p>` : '') : '<p>No official filing in AMLPro names a wallet of these cases.</p>') +
      (sites ? `<p class="mt">Websites on the phishing list:</p>${sites}` : '<p>No website of these cases is on the phishing list.</p>') +
      `<p class="hint">Phishing list: ${e(list.name)}, ${e(list.date)}, ${e(list.licence)}. ${e(r.note)}</p>`;
  };

  globalThis.caseCampaignHtml = function (d) {
    const title = Object.fromEntries(d.cases.map(c => [c.id, c.title])), others = d.cases.filter(c => c.id !== d.case_id);
    const limits = (d.partial ? `<p class="hint"><b>Only your ${e(d.cases_compared)} most recently changed cases were compared.</b></p>` : '');
    const services = d.services.length ? `<details class="mt"><summary>Services also used in other cases (${d.services.length}), which connect nothing</summary><div class="tablewrap">${table(['Kind', 'Shared', 'Cases'], rows(d.services, title))}</div></details>` : '';
    if (!others.length) return `<p>No connected case found among ${many(d.cases_compared, 'case')} that you can open.</p>${limits}${records(d.public_records, title)}${services}<p class="hint">${e(d.note)}</p>`;
    return `<p><b>${many(d.case_count - 1, 'connected case')}</b> among ${many(d.cases_compared, 'case')} that you can open.</p>${limits}` +
      `<div class="tablewrap">${table(['Case', 'Status', 'Connection', ''], others.map(c => [`${e(c.title)}<br><span class="hint">${e(c.id)}</span>`, e(c.status), c.steps === 1 ? 'shares a record with this case' : `through ${many(c.steps - 1, 'other case')}`,
        `<button class="btn secondary sm" type="button" data-campaign-open="${e(c.id)}">Open case</button>`]))}</div>` + (d.case_count > d.cases.length ? '<p class="hint">Not all connected cases are listed.</p>' : '') +
      `<h4 class="mt">What they share</h4><div class="tablewrap">${table(['Kind', 'Shared', 'Cases'], rows(d.shared, title))}</div>` + (d.shared_count > d.shared.length ? `<p class="hint">${e(d.shared_count - d.shared.length)} more are not shown.</p>` : '') +
      (d.losses.length ? `<h4 class="mt">Losses recorded in these cases</h4><div class="tablewrap">${table(['Asset', 'Confirmed', 'Estimated', 'Entries', 'Cases'], d.losses.map(l => [e(l.asset), e(l.confirmed), e(l.estimated), e(l.entries) + (l.without_amount ? ` <span class="hint">(${e(l.without_amount)} without an amount)</span>` : ''), e(l.cases)]))}</div>` : '') +
      facts(d.facts, title) + records(d.public_records, title) + services + `<p class="hint">${e(d.note)}</p>`;
  };

  document.addEventListener('DOMContentLoaded', () => {
    const form = $('clForm');
    if (!form) return;
    form.parentElement.insertAdjacentHTML('afterend', '<div class="card mt" id="ccaCard"><div class="sectionhead"><div><h3 style="font-size:14px">Connected cases</h3><small>Other cases with the same wallet, transaction or website</small></div>' +
      '<button class="btn secondary" type="button" id="ccaBtn">Find connected cases</button></div><div id="ccaOut" aria-live="polite"></div></div>');
    const before = openCase;
    openCase = async function (id) { $('ccaOut').innerHTML = ''; return before(id); };
    $('ccaCard').addEventListener('click', async ev => {
      const open = ev.target.closest('[data-campaign-open]');
      if (open) { openCase(open.dataset.campaignOpen); return; }
      if (!ev.target.closest('#ccaBtn') || !selectedCaseId) return;
      const id = selectedCaseId, button = $('ccaBtn');
      button.disabled = true;
      let html;
      try { html = globalThis.caseCampaignHtml(await api(`/api/v1/cases/${encodeURIComponent(id)}/campaign`)); }
      catch (err) { html = `<div class="message error">${e(err.message)}</div>`; }
      finally { button.disabled = false; }
      if (selectedCaseId === id) $('ccaOut').innerHTML = html;
    });
  });
})();
