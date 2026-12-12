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

  function rows(network) {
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
      return {key: item.key, label: item.label, declared: isDeclared, liveStatus};
    });
  }

  function matrixHtml(network) {
    const data = rows(network);
    return '<details class="network-capability-matrix"><summary>Capability matrix</summary>' +
      '<p class="hint">Declarations describe adapter metadata. A live check is shown only where the source check exercised that capability. “Not declared” or “Not checked” does not prove a capability is unsupported.</p>' +
      '<div class="tablewrap"><table><thead><tr><th>Capability</th><th>Adapter declaration</th><th>Latest live check</th></tr></thead><tbody>' +
      data.map(item => '<tr><td>' + esc(item.label) + '</td><td><span class="badge ' + (item.declared ? 'b-ok' : 'b-warn') + '">' +
        (item.declared ? 'Declared' : 'Not declared') + '</span></td><td>' + esc(item.liveStatus) + '</td></tr>').join('') +
      '</tbody></table></div></details>';
  }

  function cardSummary(network) {
    const declared = Array.isArray(network?.capabilities) ? network.capabilities : [];
    if (!declared.length) return 'Capability metadata unavailable';
    const labels = new Map(MATRIX.map(item => [item.key, item.label]));
    return declared.map(key => labels.get(key) || key).join(' · ');
  }

  return {rows, matrixHtml, cardSummary};
});
