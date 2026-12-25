// AMLPro S4.14.02: compare the code of the transaction's destination contract with another contract.
'use strict';
(function () {
  const t = value => chainText(value, 200);
  const share = (label, s) => label + ': ' + (s && s.percent != null ? s.shared + ' in both (' + s.first + ' and ' + s.second + '), ' + s.percent + '% of all' : 'none found');
  const side = (name, s) => [name + ': ' + t(s.address) + ' (' + t(netName(s.network)) + ')',
    ...(s.proxy_type ? ['  ' + t(s.proxy_type) + '; compared code: ' + t(s.compared_address)] : []),
    s.error ? '  ' + t(s.error) : '  ' + s.bytes + ' bytes · code hash ' + t(s.code_hash)];

  globalThis.contractCompareText = function (d) {
    const lines = [t(d.summary), ...(d.same_contract ? [t(d.same_contract)] : []), '', ...side('First', d.first), ...side('Second', d.second)];
    if (d.result !== 'unknown') {
      lines.push('', share('Function identifiers', d.functions), share('Code sequences of 8 operations', d.code_sequences),
        ...(d.shared_code ? ['Same code, byte for byte, in pieces of 32 bytes or more: ' + d.shared_code.bytes + ' bytes in ' + d.shared_code.total + ' pieces' + (d.shared_code.percent_of_first == null ? '' : ', ' + d.shared_code.percent_of_first + '% of the first'),
          ...d.shared_code.longest.slice(0, 5).map(s => '  ' + s.bytes + ' bytes at ' + s.first_at + ' and ' + s.second_at)] : []),
        ...((d.shared_functions || []).length ? ['Functions in both: ' + d.shared_functions.map(f => t(f.function || f.selector)).join(', ')] : []),
        'Solidity version: ' + (d.compilers.first || 'not stated') + ' and ' + (d.compilers.second || 'not stated'));
      if (d.changed_constants_total) {
        lines.push('', 'Fixed values that differ: ' + d.changed_constants_total);
        for (const c of d.changed_constants) lines.push('  ' + t(c.first) + '\n  → ' + t(c.second));
        if (d.changed_constants_total > d.changed_constants.length) lines.push('  More are not shown.');
      }
    }
    lines.push('', d.limits, 'Source: ' + t(d.source) + '. Retrieved: ' + t(d.retrieved_at) + '.');
    return lines.join('\n');
  };

  document.addEventListener('DOMContentLoaded', () => {
    const card = $('txContractCard');
    if (!card) return;
    card.insertAdjacentHTML('beforeend', '<form id="ccmpForm" class="formrow mt"><select class="field" id="ccmpNet" aria-label="Network of the other contract"></select>' +
      '<input class="field address" id="ccmpAddress" maxlength="42" placeholder="Another contract address" aria-label="Another contract address" required style="flex:1 1 280px;min-width:0">' +
      '<button class="btn secondary" type="submit" id="ccmpBtn">Compare code</button></form><pre id="ccmpOutput" class="message hidden" aria-live="polite" ' +
      'style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:420px;overflow:auto"></pre>');
    const fill = () => {
      const nets = Object.values(NET_BY).filter(n => n.family === 'EVM');
      if ($('ccmpNet').options.length !== nets.length) $('ccmpNet').innerHTML = nets.map(n => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.name)}</option>`).join('');
      if (TX && NET_BY[TX.network]?.family === 'EVM' && !$('ccmpAddress').value) $('ccmpNet').value = TX.network;
    };
    $('ccmpForm').addEventListener('focusin', fill);
    let shown = null;
    new MutationObserver(() => {  // another transaction was opened: the old answer no longer belongs to this page
      fill();
      if (shown && shown !== TX) { shown = null; $('ccmpOutput').textContent = ''; $('ccmpOutput').classList.add('hidden'); }
    }).observe($('txId'), {childList: true, characterData: true, subtree: true});
    $('ccmpForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const output = $('ccmpOutput'), button = $('ccmpBtn'), other = $('ccmpAddress').value.trim(), transaction = TX;
      if (!TX || button.disabled) return;
      output.classList.remove('hidden');
      shown = transaction;
      if (NET_BY[TX.network]?.family !== 'EVM' || !TX.to || !/^0x[0-9a-fA-F]{40}$/.test(other)) {
        output.textContent = 'This needs an EVM transaction with a destination contract, and another contract address.';
        return;
      }
      button.disabled = true;
      output.textContent = 'Reading both contracts…';
      try {
        const data = await api('/api/v1/intel/contract/' + encodeURIComponent(TX.network) + '/' + encodeURIComponent(TX.to) + '?section=compare&other_network=' +
          encodeURIComponent($('ccmpNet').value) + '&other=' + other);
        if (TX === transaction) output.textContent = globalThis.contractCompareText(data);
      } catch (err) {
        if (TX === transaction) output.textContent = 'The contracts could not be compared. ' + t(err && err.message);
      } finally { button.disabled = false; }
    });
  });
})();
