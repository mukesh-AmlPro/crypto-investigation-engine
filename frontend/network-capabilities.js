(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AMLProNetworkCapabilities = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  const MATRIX = Object.freeze([
    {key: 'validate', label: 'Address validation'},
    {key: 'balance', label: 'Native balance'},
    {key: 'history', label: 'Wallet history'},
    {key: 'transaction', label: 'Transaction lookup'},
    {key: 'tokens', label: 'Token activity', aliases: ['token', 'token_history', 'token_transfers']},
    {key: 'trace', label: 'Fund tracing'},
    {key: 'call_trace', label: 'EVM call trace'},
    {key: 'decoding', label: 'Transaction decoding'},
    {key: 'cross_chain', label: 'Cross-chain correlation'},
    {key: 'monitoring', label: 'Wallet monitoring'}
  ]);

  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  function structuralStatus(contract, item, state) {
    if (state === 'loading') return 'Loading';
    if (state !== 'available' || !contract || !Array.isArray(contract.capability_contracts)) return 'Unavailable';
    const names = [item.key, ...(item.aliases || [])];
    const row = contract.capability_contracts.find(entry => entry && names.includes(entry.capability));
    if (!row) return 'Not assessed';
    if (row.status === 'PASS' || row.status === 'FAIL') return row.status;
    return 'Unknown';
  }

  function overallContractStatus(contract, state) {
    if (state === 'loading') return 'Loading';
    if (state !== 'available' || !contract) return 'Unavailable';
    if (contract.adapter_contract_status === 'PASS' || contract.adapter_contract_status === 'FAIL') return contract.adapter_contract_status;
    return 'Unknown';
  }

  function rows(network, contract, state) {
    const declared = new Set(Array.isArray(network?.capabilities) ? network.capabilities : []);
    const checks = network?.health?.checks && typeof network.health.checks === 'object'
      ? network.health.checks : {};
    return MATRIX.map(item => {
      const names = [item.key, ...(item.aliases || [])];
      const isDeclared = names.some(name => declared.has(name));
      const liveCheck = ['balance', 'history'].includes(item.key) ? checks[item.key] : null;
      let liveStatus = 'Not checked';
      if (liveCheck === 'ok') liveStatus = 'Passed at latest live source check';
      else if (typeof liveCheck === 'string' && liveCheck.startsWith('partial')) liveStatus = liveCheck;
      else if (typeof liveCheck === 'string' && liveCheck.startsWith('needs key')) liveStatus = liveCheck;
      else if (typeof liveCheck === 'string' && liveCheck.startsWith('not supported')) liveStatus = liveCheck;
      else if (typeof liveCheck === 'string' && liveCheck.startsWith('failed')) liveStatus = liveCheck;
      return {key: item.key, label: item.label, declared: isDeclared,
        contractStatus: structuralStatus(contract, item, state), liveStatus};
    });
  }

  const STATUS_CLASS = {PASS: 'b-ok', FAIL: 'b-bad', Loading: 'b-warn', Unavailable: 'b-warn',
    Unknown: 'b-warn', 'Not assessed': 'b-warn'};

  function contractBadge(status) {
    const safe = STATUS_CLASS[status] ? status : 'Unknown';
    return '<span class="badge ' + STATUS_CLASS[safe] + '">' + esc(safe) + '</span>';
  }

  function matrixHtml(network, contract, state) {
    const data = rows(network, contract, state);
    const overall = overallContractStatus(contract, state);
    return '<details class="network-capability-matrix"><summary>Capability matrix</summary>' +
      '<p class="hint">Adapter declarations are metadata. Structural contract evidence checks that declared adapter methods exist at runtime; it is not a functional test or live-source result. A latest live check is shown only where the source check exercised that capability. “Not declared,” “Not assessed,” and “Not checked” do not prove a capability is unsupported.</p>' +
      '<p class="hint">Adapter contract status: ' + contractBadge(overall) + ' · Evidence: AMLPro runtime structural inspection (' + esc(contract?.evidence_kind || 'adapter_contract status unavailable') + '). The API supplies no observation timestamp.</p>' +
      '<div class="tablewrap"><table><thead><tr><th>Capability</th><th>Adapter declaration</th><th>Structural contract</th><th>Latest live check</th></tr></thead><tbody>' +
      data.map(item => '<tr><td>' + esc(item.label) + '</td><td><span class="badge ' + (item.declared ? 'b-ok' : 'b-warn') + '">' +
        (item.declared ? 'Declared' : 'Not declared') + '</span></td><td>' + contractBadge(item.contractStatus) +
        (item.contractStatus === 'Not assessed' ? ' by adapter contract' : '') + '</td><td>' + esc(item.liveStatus) + '</td></tr>').join('') +
      '</tbody></table></div></details>';
  }

  function cardSummary(network) {
    const declared = Array.isArray(network?.capabilities) ? network.capabilities : [];
    if (!declared.length) return 'Capability metadata unavailable';
    const labels = new Map(MATRIX.map(item => [item.key, item.label]));
    return declared.map(key => labels.get(key) || key).join(' · ');
  }

  function cardContractSummary(contract, state) {
    const status = overallContractStatus(contract, state);
    return status + ' (structural only; not a live capability check)';
  }

  return {rows, matrixHtml, cardSummary, cardContractSummary};
});
