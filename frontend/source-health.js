(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AMLProSourceHealth = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
  function checkLabel(value) {
    if (value === 'ok') return 'Passed';
    if (typeof value !== 'string') return 'Recorded';
    const lower = value.toLowerCase();
    if (lower.startsWith('needs key')) return 'Provider key required';
    if (lower.startsWith('partial')) return 'Partial coverage';
    if (lower.startsWith('not supported')) return 'Not supported by adapter';
    if (lower.startsWith('failed')) return 'Failed';
    return 'Recorded';
  }
  function checkedAt(value) {
    if (!value) return 'Not checked';
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? 'Timestamp unavailable' : parsed.toLocaleString();
  }
  function render(items) {
    if (!items || typeof items !== 'object' || Array.isArray(items)) return '<p class="notice">Source health data is unavailable.</p>';
    const rows = Object.entries(items).sort(([a], [b]) => a.localeCompare(b));
    if (!rows.length) return '<p class="notice">No network source checks have been recorded yet.</p>';
    return '<div class="tablewrap"><table><thead><tr><th>Network</th><th>Latest check</th><th>Latest block</th><th>Checked at</th><th>Capability checks</th></tr></thead><tbody>' +
      rows.map(([network, item]) => {
        const checks = item && item.checks && typeof item.checks === 'object' ? Object.entries(item.checks) : [];
        const checkSummary = checks.length
          ? '<details><summary>' + checks.length + ' recorded</summary><ul>' + checks.map(([name, result]) =>
            '<li>' + esc(name) + ': ' + esc(checkLabel(result)) + '</li>').join('') + '</ul></details>'
          : 'No capability details';
        return '<tr><td>' + esc(network) + '</td><td>' + esc(item?.status || 'Unknown') +
          (item?.error ? '<br><span class="hint">Source check reported an error</span>' : '') +
          '</td><td>' + esc(item?.latest_block || 'Unavailable') + '</td><td>' +
          esc(checkedAt(item?.checked_at)) + '</td><td>' + checkSummary + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }
  return {render, checkLabel, checkedAt};
});
