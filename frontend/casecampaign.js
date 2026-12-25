// AMLPro S8.11.01: cases that record the same wallet, transaction or website as the open case.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const many = (n, one, more) => `${e(n)} ${n === 1 ? one : more || one + 's'}`;
  const value = s => s.kind === 'wallet' ? addrLink(s.network, s.value, s.value) : s.kind === 'transaction' && s.network ? txLink(s.network, s.value) : `<span class="mono">${e(s.value)}</span>`;
  const rows = (items, title) => items.map(s => [`${e(s.kind)}${s.network ? '<br><span class="hint">' + e(netName(s.network)) + '</span>' : ''}`, value(s) + (s.service ? `<br><span class="hint">${e(s.service)}</span>` : ''),
    s.cases.map(c => `${e(title[c.id] || c.id)} <span class="hint">(${e(c.recorded_as.join(', '))})</span>`).join('<br>')]);

  globalThis.caseCampaignHtml = function (d) {
    const title = Object.fromEntries(d.cases.map(c => [c.id, c.title])), others = d.cases.filter(c => c.id !== d.case_id);
    const limits = (d.partial ? `<p class="hint"><b>Only your ${e(d.cases_compared)} most recently changed cases were compared.</b></p>` : '');
    const services = d.services.length ? `<details class="mt"><summary>Services also used in other cases (${d.services.length}), which connect nothing</summary><div class="tablewrap">${table(['Kind', 'Shared', 'Cases'], rows(d.services, title))}</div></details>` : '';
    if (!others.length) return `<p>No connected case found among ${many(d.cases_compared, 'case')} that you can open.</p>${limits}${services}<p class="hint">${e(d.note)}</p>`;
    return `<p><b>${many(d.case_count - 1, 'connected case')}</b> among ${many(d.cases_compared, 'case')} that you can open.</p>${limits}` +
      `<div class="tablewrap">${table(['Case', 'Status', 'Connection', ''], others.map(c => [`${e(c.title)}<br><span class="hint">${e(c.id)}</span>`, e(c.status), c.steps === 1 ? 'shares a record with this case' : `through ${many(c.steps - 1, 'other case')}`,
        `<button class="btn secondary sm" type="button" data-campaign-open="${e(c.id)}">Open case</button>`]))}</div>` + (d.case_count > d.cases.length ? '<p class="hint">Not all connected cases are listed.</p>' : '') +
      `<h4 class="mt">What they share</h4><div class="tablewrap">${table(['Kind', 'Shared', 'Cases'], rows(d.shared, title))}</div>` + (d.shared_count > d.shared.length ? `<p class="hint">${e(d.shared_count - d.shared.length)} more are not shown.</p>` : '') +
      (d.losses.length ? `<h4 class="mt">Losses recorded in these cases</h4><div class="tablewrap">${table(['Asset', 'Confirmed', 'Estimated', 'Entries', 'Cases'], d.losses.map(l => [e(l.asset), e(l.confirmed), e(l.estimated), e(l.entries) + (l.without_amount ? ` <span class="hint">(${e(l.without_amount)} without an amount)</span>` : ''), e(l.cases)]))}</div>` : '') +
      services + `<p class="hint">${e(d.note)}</p>`;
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
