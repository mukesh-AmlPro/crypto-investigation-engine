// AMLPro S7.13.01: stored results that rest on a disputed label, for the Super Admin who decides on the report.
'use strict';
(function () {
  const e = s => escapeHtml(s), when = s => s ? e(String(s).slice(0, 16).replace('T', ' ')) + ' UTC' : '';
  const result = r => r ? `${e(r.band)}${typeof r.score === 'number' ? ' (' + e(Math.round(r.score * 10) / 10) + ')' : ''}<br><span class="hint">${when(r.at)}${r.names_label ? '<br>names the label' : ''}</span>` : '<span class="hint">none</span>';
  const link = w => w.scope === 'transaction' ? txLink(w.network, w.address) : addrLink(w.network, w.address, w.address);

  globalThis.labelImpactHtml = function (d) {
    const decided = !!d.decided_at;
    const head = `<p><b>${e(d.label.text || 'Label')}</b> (${e(d.label.category)}) on ${e(netName(d.network))} is now ${d.label.active ? 'in use, ' + e(d.label.review_status) : '<b>no longer in use</b>'}.</p>` +
      (d.status === 'correction_required' && d.label.active ? '<p class="notice">A correction was decided, but this label is still in use. Change it in the label review first; a wallet checked before that will use the old label again.</p>' : '') +
      (d.partial ? '<p class="hint"><b>There are more records than can be listed here.</b></p>' : '');
    const none = !d.wallet_count && !d.screenings.length && !d.cases.length;
    if (none) return head + '<p>No stored assessment, screening or case of your organisation holds this address.</p>' + `<p class="hint">${e(d.note)}</p>`;
    return head +
      (d.wallet_count ? `<h4 class="mt">Risk assessments (${e(d.wallet_count)}${decided ? ', ' + e(d.not_checked_since) + ' not checked since the decision' : ''})</h4><div class="tablewrap">` +
        table(['Wallet or transaction', decided ? 'Last result before the decision' : 'Last result', ...(decided ? ['Latest result after it'] : [])], d.wallets.map(w => [`<span style="word-break:break-all">${link(w)}</span><br><span class="hint">${e(netName(w.network))} · ${w.same_wallet ? 'the labelled wallet' : 'names the labelled address'}</span>`,
          result(w.before), ...(decided ? [result(w.after)] : [])])) + '</div>' : '') +
      (d.screenings.length ? `<h4 class="mt">Screenings</h4><div class="tablewrap">${table(['Wallet', 'Last result', 'Screened by'], d.screenings.map(s => [`<span style="word-break:break-all">${addrLink(s.network, s.address, s.address)}</span>`,
        `${e(s.status)}<br><span class="hint">${when(s.at)}${decided && !s.since_decision ? ' · before the decision' : ''}</span>`, e(s.email || 'Unknown user')]))}</div>` : '') +
      (d.cases.length ? `<h4 class="mt">Cases that hold this wallet</h4><ul>${d.cases.map(c => `<li>${e(c.title)} <span class="hint">(${e(c.id)}, ${e(c.status)})</span></li>`).join('')}</ul>` : '') +
      `<p class="hint">Open a wallet to check it again. ${e(d.note)}</p>`;
  };

  document.addEventListener('click', async ev => {
    const button = ev.target.closest?.('[data-label-impact]');
    if (!button) return;
    const out = button.nextElementSibling;
    button.disabled = true;
    try { out.innerHTML = globalThis.labelImpactHtml(await api(`/api/v1/labels/disputes/${encodeURIComponent(button.dataset.labelImpact)}/affected`)); }
    catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { button.disabled = false; }
  });
})();
