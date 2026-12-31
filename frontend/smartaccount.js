// AMLPro S4.13, S2.14: EIP-7702 delegation on the Wallet page; authorizations, ERC-4337 roles and who paid for whom on the Transaction page.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const base = net => '/api/v1/intel/smart-account/' + encodeURIComponent(net);
  const row = (label, html) => `<div style="overflow-wrap:anywhere"><span class="hint">${e(label)}:</span> ${html}</div>`;
  const who = (net, a, none) => a ? addrLink(net, a, a) : e(none);
  let walletSeq = 0, txSeq = 0;

  function delegationHtml(d) {
    let body = '';
    if (d.state === 'delegated') {
      const labels = (d.labels || []).map(l => `${e(l.label)} (${e(l.classification)}, ${l.source_url ? `<a class="link" href="${e(l.source_url)}" target="_blank" rel="noopener">${e(l.source)}</a>` : e(l.source)})`).join('; ');
      body = (d.warning && d.warning.length ? `<div class="message error" role="alert"><b>Warning: high-risk delegate contract.</b> ${e(d.warning.join('. '))}</div>` : '') +
        row('Delegated to', who(d.network, d.delegate)) + row('Label', labels || 'none stored; that is not evidence of low risk') +
        `<button class="btn secondary" type="button" data-evidence="${e(d.delegate)}">Contract evidence</button><pre class="message hidden" style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:320px;overflow:auto"></pre>`;
    }
    return '<div class="sectionhead"><div><h2>Wallet delegation (EIP-7702)</h2></div></div>' +
      `<p>${d.state === 'unknown' ? '<b>Unknown.</b> ' : ''}${e(d.note)}</p>${body}` +
      (d.state === 'contract' ? '' : '<button class="btn secondary mt" type="button" data-history>Show delegation history</button><div data-out></div>');
  }

  function historyHtml(net, h) {
    const items = (h.items || []).map(i => `<div class="message">${row(i.clears ? 'Signed to clear the delegation' : 'Signed to delegate to', i.clears ? '' : who(net, i.delegate))}` +
      `${row('Transaction', txLink(net, i.tx_hash))}${row('Block, chain, nonce', e(`${i.block ?? 'pending'}, ${i.chain_id}, ${i.nonce}`))}</div>`).join('');
    return (items || (h.available ? '<p class="hint">None found in what was read.</p>' : '')) + `<p class="hint">${e(h.note)}</p>`;
  }

  globalThis.delegationFor = async function (network, address) {
    const box = $('wDelegation'), seq = ++walletSeq;
    box.classList.add('hidden');
    if (NET_BY[network]?.family !== 'EVM') return;
    let d;
    try { d = await api(`${base(network)}/address/${encodeURIComponent(address)}/delegation`); }
    catch (err) { d = {network, state: 'unknown', note: 'Delegation could not be checked. ' + err.message}; }
    if (seq !== walletSeq) return;
    box.innerHTML = delegationHtml(d);
    box.classList.remove('hidden');
    box.onclick = async ev => {
      const b = ev.target.closest('button[data-evidence], button[data-history]');
      if (!b) return;
      b.disabled = true;
      const contract = b.dataset.evidence, out = contract ? b.nextElementSibling : box.querySelector('[data-out]');
      out.classList.remove('hidden'); out.textContent = 'Reading…';
      try {
        if (contract) out.textContent = contractForensicsText(await api(`/api/v1/intel/contract/${encodeURIComponent(network)}/${encodeURIComponent(contract)}?section=forensics`));
        else out.innerHTML = historyHtml(network, await api(`${base(network)}/address/${encodeURIComponent(address)}/history`));
      } catch (err) { out.textContent = 'Not available: ' + err.message; }
      finally { b.disabled = false; }
    };
  };

  const EFFECT = {'took effect': 'b-warn', skipped: '', 'not confirmed': 'b-warn'};

  const wait = s => s == null ? 'unknown' : s >= 86400 ? +(s / 86400).toFixed(1) + ' days' : s >= 3600 ? +(s / 3600).toFixed(1) + ' hours' : s + ' seconds';

  // S5.12.04: a contract change that had to wait in a timelock.
  function timelockHtml(net, t) {
    return '<div class="sectionhead mt"><div><h2>Timelock steps</h2><small>Contract calls that must wait before they can run.</small></div></div>' +
      t.items.map(s => `<div class="message"><b>${e(s.function || (s.selector ? 'Function ' + s.selector : s.step === 'cancelled' ? 'Operation' : 'Payment without a function call'))}</b> <span class="badge ${s.step === 'planned' ? 'b-warn' : ''}">${e(s.step)}</span>` +
        row('Timelock', who(net, s.contract) + (s.confirmed ? ` ${e(s.style)}` : ' <b>unconfirmed</b>: it did not answer like a timelock, so its events may say anything')) +
        (s.target ? row('Contract to be called', who(net, s.target)) : '') +
        (s.value_wei && s.value_wei !== '0' ? row('Native coin sent (wei)', e(s.value_wei)) : '') +
        (s.arguments && s.arguments !== '0x' ? `<details><summary>Call data</summary><div class="mono" style="overflow-wrap:anywhere">${e(s.arguments)}${s.arguments_cut ? '…' : ''}</div></details>` : '') +
        (s.delay_seconds != null ? row('Wait set for this call', e(wait(s.delay_seconds))) : '') + (s.earliest_at ? row('Earliest time', e(fmtTime(s.earliest_at))) : '') +
        row('Shortest wait allowed now', e(wait(s.minimum_delay_seconds))) + row('State now', e(s.state_now) + (s.ready_at ? ', can run from ' + e(fmtTime(s.ready_at)) : '')) +
        row('Operation', `<span class="mono">${e(s.operation)}</span>`) + '</div>').join('') +
      `<p class="hint">${t.omitted ? e(t.omitted) + ' more steps are not shown. ' : ''}${t.unreadable ? e(t.unreadable) + ' timelock events could not be read. ' : ''}${e(t.note)}</p>`;
  }

  // S2.14: what an operation did and who paid; transfers and calls that one address signed and another sent.
  const sum = m => `${e(m.amount ?? (m.raw == null ? 'unknown amount of' : m.raw + ' raw units of'))} ${e(m.symbol || m.token)}`;

  function operationHtml(o, s, who2) {
    const coin = e(s.symbol || ''), list = (rows, total, one) => rows.map(one).join('<br>') + (total > rows.length ? `<br><span class="hint">${e(total - rows.length)} more are not shown.</span>` : '');
    const payer = o.gas_payer === 'paymaster' ? `${who2(o.paymaster)} (paymaster), ${e(o.gas_paid)} ${coin} <span class="badge">sponsored</span>` : o.gas_payer === 'account' ? `the account itself, ${e(o.gas_paid)} ${coin}` :
      o.gas_payer === 'sender' ? 'the sender of the transaction; the operation paid nothing back <span class="badge">sponsored</span>' : o.paymaster ? `${who2(o.paymaster)} (paymaster, as this contract reports)` : 'unknown';
    return row('Gas paid by', payer) + (o.gas_payer === 'paymaster' && o.paid_to_paymaster ? row('Paid to that paymaster in this transaction', o.paid_to_paymaster.map(sum).join(', ') || 'no token payment to its address was seen') : '') +
      (o.verified ? row('The account was told to call', o.calls ? (list(o.calls, o.calls_total, c => `${who2(c.to)} ${e(c.function || (c.selector ? 'function ' + c.selector : 'payment without a function call'))}${c.value && c.value !== '0' ? ` with ${e(c.value)} ${coin}` : ''}${c.runs_foreign_code ? ' <span class="badge b-warn">runs that contract\'s code as its own</span>' : ''}`) || 'nothing') + (o.calls_note ? ` <span class="hint">(${e(o.calls_note)})</span>` : '') : `not read: ${e(o.calls_note || 'unknown')}`) +
        row('Tokens moved while it ran', o.moves ? list(o.moves, o.moves_total, m => `${e(m.way)} ${sum(m)} ${m.way === 'sent' ? 'to' : 'from'} ${who2(m.other)}`) || 'none for this account' : 'unknown') : '');
  }

  function signedHtml(s, who2) {
    return '<div class="sectionhead mt"><div><h2>Signed by one, sent by another</h2><small>The address that signed gave the order. The sender only carried it and paid the network.</small></div></div>' +
      s.signed.map(x => `<div class="message"><b>${x.kind === 'relayed call' ? 'Relayed call' : 'Signed token transfer'}</b> ${x.sponsored ? '<span class="badge">sponsored</span>' : ''} ${x.success ? '' : '<span class="badge b-warn">failed</span>'}` +
        row('Signed by', who2(x.signer) + (x.proven ? ' (signature checked)' : ' <b>not proven here</b>: the contract reports it, but the signature is not in the transaction in a form that could be checked')) + row('Sent and paid by', who2(x.sent_by, 'unknown')) +
        (x.kind === 'relayed call' ? row('Contract called', x.call ? `${who2(x.call.to)} ${e(x.call.function || (x.call.selector ? 'function ' + x.call.selector : 'payment without a function call'))}${x.call.value && x.call.value !== '0' ? ` with ${e(x.call.value)} ${e(s.symbol || '')}` : ''}` : 'not known') + row('Forwarder', who2(x.contract)) :
          row('Moved', `${sum(x)} to ${who2(x.to, 'unknown')}`) + row('Token contract', who2(x.contract))) + '</div>').join('') +
      (s.signed_total > s.signed.length ? `<p class="hint">${e(s.signed_total - s.signed.length)} more are not shown.</p>` : '');
  }

  function txHtml(d) {
    const net = d.network, a = d.authorizations, ops = d.user_operations || [], s = d.sponsored || {};
    const who2 = (x, none) => who(net, x, none) + ((s.labels || {})[x] || []).map(l => ` <small class="hint">${e(l)}</small>`).join('');
    let out = '';
    if (a) {
      out += '<div class="sectionhead"><div><h2>Delegation authorizations (EIP-7702)</h2><small>The account that paid for the transaction and the one that signed an authorization can be different people.</small></div></div>' +
        row('Transaction paid by', who(net, d.paid_by, 'unknown')) + (a.error ? `<p class="hint">${e(a.error)}</p>` : '') +
        a.items.map((x, i) => `<div class="message"><b>Authorization ${i + 1}</b> <span class="badge ${EFFECT[x.effect] ?? 'b-warn'}">${e(x.effect)}</span>` +
          row('Signed by', who2(x.authority, x.problem || 'unknown')) + (x.sponsored == null ? '' : row('Paid for by', x.sponsored ? 'another account <span class="badge">sponsored</span>' : 'the signer')) +
          row(x.clears ? 'Clears the delegation' : 'Delegates to', x.clears ? '' : who(net, x.delegate, 'unknown')) +
          row('Chain, nonce', e(`${x.chain_id === '0' ? 'any chain (0)' : x.chain_id ?? 'unknown'}, ${x.nonce ?? 'unknown'}`)) +
          `<p class="hint">${e(x.basis)}</p></div>`).join('') +
        (a.truncated ? '<p class="hint">Only the first authorizations are shown.</p>' : '');
    }
    if (ops.length) {
      out += '<div class="sectionhead mt"><div><h2>User operations (ERC-4337)</h2><small>The bundler only sent the transaction. It is not the account that acted.</small></div></div>' +
        ops.map((o, i) => `<div class="message"><b>Operation ${i + 1}</b> <span class="badge ${o.success ? 'b-ok' : 'b-warn'}">${o.success ? 'executed' : 'failed'}</span>` +
          row('Account that acted', who2(o.account)) + row('Bundler (sent the transaction)', who2(o.bundler, 'unknown')) + operationHtml(o, s, who2) +
          row('Beneficiary (received the gas fee)', who2(o.beneficiary, 'not read') + (o.beneficiary && o.beneficiary_basis ? ` <small class="hint">${e(o.beneficiary_basis)}</small>` : '')) +
          row('EntryPoint', who(net, o.entry_point) + (o.verified ? ` ${e(o.entry_point_version)}, known address with code` : ' <b>unverified</b>: this contract may report anything')) +
          '</div>').join('');
    }
    if (s.signed && s.signed.length) out += signedHtml(s, who2);
    if (s.fee) out += row('Network fee of the whole transaction', `${s.fee.at_least ? 'at least ' : ''}${e(s.fee.amount)} ${e(s.fee.symbol)}, paid by ${who2(s.fee.paid_by, 'unknown')}` + (s.fee.paid_back == null ? '' : `; the operations paid back ${e(s.fee.paid_back)} ${e(s.fee.symbol)}`));
    out += (s.notes || []).map(n => `<p class="hint">${e(n)}</p>`).join('');
    if (d.timelock) out += timelockHtml(net, d.timelock);
    return out;
  }

  globalThis.smartTxFor = async function (network, hash) {
    const box = $('txSmart'), seq = ++txSeq;
    box.classList.add('hidden'); box.innerHTML = '';
    if (NET_BY[network]?.family !== 'EVM') return;
    let html;
    try { html = txHtml(await api(`${base(network)}/tx/${encodeURIComponent(hash)}`)); }
    catch (err) { html = `<p class="hint">Delegation authorizations, user operations, sponsored transfers and timelock steps could not be checked: ${e(err.message)}</p>`; }
    if (seq !== txSeq || !html) return;
    box.innerHTML = html; box.classList.remove('hidden');
  };

  globalThis.smartAccountUi = {delegationHtml, historyHtml, txHtml};
})();
