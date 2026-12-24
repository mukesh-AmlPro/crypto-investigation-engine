// AMLPro S4.13: EIP-7702 delegation on the Wallet page; authorizations and ERC-4337 roles on the Transaction page.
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

  function txHtml(d) {
    const net = d.network, a = d.authorizations, ops = d.user_operations || [];
    let out = '';
    if (a) {
      out += '<div class="sectionhead"><div><h2>Delegation authorizations (EIP-7702)</h2><small>The account that paid for the transaction and the one that signed an authorization can be different people.</small></div></div>' +
        row('Transaction paid by', who(net, d.paid_by, 'unknown')) + (a.error ? `<p class="hint">${e(a.error)}</p>` : '') +
        a.items.map((x, i) => `<div class="message"><b>Authorization ${i + 1}</b> <span class="badge ${EFFECT[x.effect] ?? 'b-warn'}">${e(x.effect)}</span>` +
          row('Signed by', who(net, x.authority, x.problem || 'unknown')) +
          row(x.clears ? 'Clears the delegation' : 'Delegates to', x.clears ? '' : who(net, x.delegate, 'unknown')) +
          row('Chain, nonce', e(`${x.chain_id === '0' ? 'any chain (0)' : x.chain_id ?? 'unknown'}, ${x.nonce ?? 'unknown'}`)) +
          `<p class="hint">${e(x.basis)}</p></div>`).join('') +
        (a.truncated ? '<p class="hint">Only the first authorizations are shown.</p>' : '');
    }
    if (ops.length) {
      out += '<div class="sectionhead mt"><div><h2>User operations (ERC-4337)</h2><small>The bundler only sent the transaction. It is not the account that acted.</small></div></div>' +
        ops.map((o, i) => `<div class="message"><b>Operation ${i + 1}</b> <span class="badge ${o.success ? 'b-ok' : 'b-warn'}">${o.success ? 'executed' : 'failed'}</span>` +
          row('Account that acted', who(net, o.account)) + row('Bundler (sent the transaction)', who(net, o.bundler, 'unknown')) +
          row('Paymaster (paid gas)', who(net, o.paymaster, 'none reported')) + row('Beneficiary (received the gas fee)', who(net, o.beneficiary, 'not read')) +
          row('EntryPoint', who(net, o.entry_point) + (o.verified ? ` ${e(o.entry_point_version)}, known address with code` : ' <b>unverified</b>: this contract may report anything')) +
          '</div>').join('');
    }
    return out;
  }

  globalThis.smartTxFor = async function (network, hash) {
    const box = $('txSmart'), seq = ++txSeq;
    box.classList.add('hidden'); box.innerHTML = '';
    if (NET_BY[network]?.family !== 'EVM') return;
    let html;
    try { html = txHtml(await api(`${base(network)}/tx/${encodeURIComponent(hash)}`)); }
    catch (err) { html = `<p class="hint">Delegation authorizations and user operations could not be checked: ${e(err.message)}</p>`; }
    if (seq !== txSeq || !html) return;
    box.innerHTML = html; box.classList.remove('hidden');
  };

  globalThis.smartAccountUi = {delegationHtml, historyHtml, txHtml};
})();
