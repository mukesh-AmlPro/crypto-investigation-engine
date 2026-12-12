(function (root, factory) {
  'use strict';
  const api = factory(root);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AMLProSourceHealth = api;
})(typeof window !== 'undefined' ? window : globalThis, function (root) {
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
  function ageSince(value, now = Date.now()) {
    const then = value ? Date.parse(value) : NaN;
    if (!Number.isFinite(then) || !Number.isFinite(Number(now)) || then > Number(now)) return 'Age unavailable';
    const minutes = Math.floor((Number(now) - then) / 60000);
    if (minutes < 1) return 'less than 1 minute';
    if (minutes < 60) return minutes + ' minute' + (minutes === 1 ? '' : 's');
    const hours = Math.floor(minutes / 60), remaining = minutes % 60;
    if (hours < 24) return hours + ' hour' + (hours === 1 ? '' : 's') + (remaining ? ' ' + remaining + ' minute' + (remaining === 1 ? '' : 's') : '');
    const days = Math.floor(hours / 24), remainingHours = hours % 24;
    return days + ' day' + (days === 1 ? '' : 's') + (remainingHours ? ' ' + remainingHours + ' hour' + (remainingHours === 1 ? '' : 's') : '');
  }
  function measuredDuration(value) {
    return Number.isFinite(value) && value >= 0 ? value + ' ms' : 'Unavailable';
  }
  function historySourceEvents(events) {
    if (!Array.isArray(events) || !events.length) return '<p class="hint">No source-specific check events recorded.</p>';
    return '<div class="tablewrap"><table><thead><tr><th>Checked</th><th>Status</th><th>Observed check duration</th><th>Safe error code</th></tr></thead><tbody>' +
      events.map(event => '<tr><td>' + esc(checkedAt(event?.checked_at)) + '</td><td>' + esc(event?.status || 'Unknown') +
        '</td><td>' + esc(measuredDuration(event?.latency_ms)) + '</td><td>' + esc(event?.error_code || '—') + '</td></tr>').join('') +
      '</tbody></table></div>';
  }
  function sourceRows(sources, now) {
    if (!sources || typeof sources !== 'object' || Array.isArray(sources) || !Object.keys(sources).length) {
      return '<p class="hint">Per-source observations have not been recorded.</p>';
    }
    return Object.entries(sources).sort(([a], [b]) => a.localeCompare(b)).map(([capability, entries]) => {
      if (!Array.isArray(entries) || !entries.length) return '';
      return '<h4>' + esc(capability) + ' capability</h4><ul>' + entries.map(source => {
        const name = source?.source_name || source?.source_id || 'Unknown source';
        const attribution = source?.attribution === 'identified' && source?.source_name ? 'identified source' : 'unknown attribution';
        return '<li><details><summary>' + esc(name) + ' — ' + esc(attribution) + ' — ' + esc(source?.status || 'Unknown') + '</summary>' +
          '<p>Checked: ' + esc(checkedAt(source?.checked_at)) + '<br>Last successful check: ' +
          esc(source?.last_success_at ? checkedAt(source.last_success_at) + ' (' + ageSince(source.last_success_at, now) + ' ago)' : 'Not recorded') +
          '<br>Observed total check duration: ' + esc(measuredDuration(source?.latency_ms)) +
          '<br>Safe error code: ' + esc(source?.error_code || '—') + '</p>' +
          '<details><summary>Recent source events (' + (Array.isArray(source?.events) ? source.events.length : 0) + ')</summary>' +
          historySourceEvents(source?.events) + '</details></details></li>';
      }).join('') + '</ul>';
    }).join('');
  }
  function renderHistory(item, now = Date.now()) {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return '<p class="notice">No saved health history is available for this network.</p>';
    const events = Array.isArray(item.events) ? item.events : [];
    const lastSuccess = item.last_success_at
      ? esc(checkedAt(item.last_success_at)) + ' (' + esc(ageSince(item.last_success_at)) + ' ago)'
      : 'Not recorded';
    const eventTable = events.length
      ? '<div class="tablewrap"><table><thead><tr><th>Checked</th><th>Status</th><th>Block at check</th><th>Observed total check duration</th><th>Safe error code</th></tr></thead><tbody>' +
        events.map(event => '<tr><td>' + esc(checkedAt(event?.checked_at)) + '</td><td>' + esc(event?.status || 'Unknown') +
          '</td><td>' + esc(event?.latest_block || 'Unavailable') + '</td><td>' + esc(measuredDuration(event?.latency_ms)) +
          '</td><td>' + esc(event?.error_code || '—') + '</td></tr>').join('') + '</tbody></table></div>'
      : '<p class="notice">No network check events have been recorded.</p>';
    return '<section aria-label="Saved network health history"><p><strong>Last successful check:</strong> ' + lastSuccess + '</p>' +
      '<h4>Recent network checks</h4>' + eventTable + '<h4>Per-source observations</h4>' + sourceRows(item.sources, now) +
      '<p class="hint">History is bounded. Duration is the total measured balance/history check, not provider-only latency. This API does not expose background job execution status or a reference block height for calculating chain lag.</p></section>';
  }
  function render(items) {
    if (!items || typeof items !== 'object' || Array.isArray(items)) return '<p class="notice">Source health data is unavailable.</p>';
    const rows = Object.entries(items).sort(([a], [b]) => a.localeCompare(b));
    if (!rows.length) return '<p class="notice">No network source checks have been recorded yet.</p>';
    return '<div class="tablewrap"><table><thead><tr><th>Network</th><th>Latest check</th><th>Latest block</th><th>Checked at</th><th>Capability checks</th><th>History</th></tr></thead><tbody>' +
      rows.map(([network, item]) => {
        const checks = item && item.checks && typeof item.checks === 'object' ? Object.entries(item.checks) : [];
        const checkSummary = checks.length
          ? '<details><summary>' + checks.length + ' recorded</summary><ul>' + checks.map(([name, result]) =>
            '<li>' + esc(name) + ': ' + esc(checkLabel(result)) + '</li>').join('') + '</ul></details>'
          : 'No capability details';
        return '<tr><td>' + esc(network) + '</td><td>' + esc(item?.status || 'Unknown') +
          (item?.error ? '<br><span class="hint">Source check reported an error</span>' : '') +
          '</td><td>' + esc(item?.latest_block || 'Unavailable') + '</td><td>' +
          esc(checkedAt(item?.checked_at)) + '</td><td>' + checkSummary + '</td><td>' +
          '<button class="btn secondary" type="button" data-health-history="' + esc(network) + '" aria-expanded="false">Load history</button>' +
          '<div class="mt" data-health-history-panel hidden></div></td></tr>';
      }).join('') + '</tbody></table></div>';
  }
  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('click', async event => {
      const button = event.target && event.target.closest ? event.target.closest('[data-health-history]') : null;
      if (!button || !button.parentNode) return;
      const panel = button.nextElementSibling;
      if (!panel) return;
      if (!panel.hidden) {
        panel.hidden = true;
        button.setAttribute('aria-expanded', 'false');
        return;
      }
      panel.hidden = false;
      button.setAttribute('aria-expanded', 'true');
      if (panel.dataset.loaded === 'true') return;
      button.disabled = true;
      panel.textContent = 'Loading saved check history…';
      try {
        if (typeof root.api !== 'function') throw new Error('History API is unavailable.');
        const network = button.getAttribute('data-health-history');
        const result = await root.api('/api/v1/chains/health/history?network=' + encodeURIComponent(network) + '&limit=20');
        panel.innerHTML = renderHistory(result && result.items && result.items[network]);
        panel.dataset.loaded = 'true';
      } catch (error) {
        panel.textContent = error && error.status === 404
          ? 'Saved health history is not available in this backend version. The latest check summary remains available above.'
          : 'Could not load saved health history right now.';
      } finally {
        button.disabled = false;
      }
    });
  }
  return {render, renderHistory, checkLabel, checkedAt, ageSince, measuredDuration};
});
