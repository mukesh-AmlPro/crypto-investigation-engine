// AMLPro: token approval investigation card on the Wallet intelligence page.
'use strict';
(function () {
  const e = s => escapeHtml(s);

  async function run() {
    if (!W.profile) { notify('Investigate a wallet first', 'error'); return; }
    const net = W.profile.network, addr = W.profile.address, out = $('wApprovalsOut'), b = $('wApprovals');
    b.disabled = true; out.innerHTML = '<div class="message">Reading approval events…</div>';
    try {
      const d = await api(`/api/v1/intel/approvals/${net}/${encodeURIComponent(addr)}`);
      const s = d.summary;
      const rows = d.approvals.map(a => [e(a.type), addrLink(net, a.token, a.token_symbol || short(a.token)),
        addrLink(net, a.spender) + (a.spender_labels.length ? `<br><span class="hint">${e(a.spender_labels.map(l => l.label).join(', '))}</span>` : ''),
        (a.unlimited ? '<span class="badge b-warn">unlimited</span>' : e(a.approved_amount ?? '—')) + (a.via ? `<br><span class="hint">${e(a.via)}</span>` : ''),
        `<span class="tag ${a.state_from_events === 'active' ? 'plan' : 'live'}">${e(a.state_from_events)}</span>`,
        a.current_allowance_checked ? e(a.current_allowance) : '—', txLink(net, a.last_change_tx) + `<br><span class="hint">${e(fmtTime(a.last_change_time))}</span>`]);
      const flows = d.spent_via_approval.map(f => [txLink(net, f.approval_tx) || '—', addrLink(net, f.spender), txLink(net, f.transfer_tx),
        e(`${f.amount} ${f.asset}`), addrLink(net, f.destination), e(f.link)]);
      out.innerHTML = `<p>${s.approval_events} approval event(s) · ${s.active_approvals} active (${s.unlimited_active} unlimited) · ${s.revoked} revoked · ` +
        `${s.transfers_not_sent_by_wallet} transfer(s) not sent by the wallet</p>` +
        table(['Type', 'Token', 'Spender', 'Approved', 'State', 'Current allowance', 'Last change'], rows) +
        `<h3 style="font-size:14px" class="mt">Transfers made by someone other than the wallet</h3>` +
        table(['Approval', 'Spender', 'Transfer', 'Amount', 'Destination', 'Link'], flows) +
        `<p class="hint">${e(d.statement)} ${e(d.revocation_note)}</p>` +
        d.coverage.events.map(c => c.note || c.error ? `<p class="hint">• ${e(c.event)}: ${e(c.note || c.error)}</p>` : '').join('') +
        `<p class="hint">• ${e(d.coverage.sender_lookups)} · ${e(d.methodology_version)}</p>`;
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { b.disabled = false; }
  }

  document.addEventListener('DOMContentLoaded', () => $('wApprovals').addEventListener('click', run));
})();
