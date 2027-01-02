// AMLPro S6.8: per-watch health presentation for existing authenticated watchlist rows.
'use strict';
(function () {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);
  const unavailable = value => value === null || value === undefined || value === ''
    ? 'Unavailable (not returned)' : String(value);
  const timestamp = (value, estimated) => {
    if (!value) return 'Unavailable (not returned)';
    return esc(value) + (estimated ? ' · estimated from the polling cycle' : '');
  };
  const checkLabels = {
    manual_only: 'Manual checks only',
    pending_current_cycle: 'Pending in current polling cycle',
    overdue: 'Overdue',
    scheduled: 'Scheduled'
  };
  const retryLabels = {
    manual_retry_only: 'Manual retry only',
    manual_checks_only: 'Manual checks only',
    retry_in_progress: 'Retry in progress',
    check_in_progress: 'Check in progress',
    retry_overdue: 'Retry overdue',
    check_overdue: 'Check overdue',
    retry_on_next_poll: 'Retry on next poll',
    scheduled: 'Scheduled'
  };

  function healthUrl(watchId) {
    return '/api/v1/monitoring/health/' + encodeURIComponent(String(watchId));
  }

  function impactHtml(impact) {
    const labels = new Map([
      ['disabled', 'Checks disabled for this watch.'],
      ['gap_reported', 'Coverage gap reported. Review unresolved alerts and reconcile missed history.'],
      ['check_failed', 'Last check failed. Transfers may be missing.'],
      ['overdue', 'Scheduled checks were missed. Alerts may be delayed.'],
      ['no_disruption_reported', 'No disruption reported by this watch.'],
    ]);
    const count = value => Number.isSafeInteger(value) && value >= 0 ? String(value) : 'Unknown';
    const elapsed = impact?.seconds_since_success;
    return '<section aria-label="Outage impact"><p><b>Outage impact</b> ' +
      (labels.get(impact?.status) || 'Coverage unknown.') + '</p><p>Unresolved coverage alerts: ' +
      count(impact?.unresolved_gap_alerts) + ' · Time since last successful check: ' +
      (count(elapsed) === 'Unknown' ? 'Unknown' : count(elapsed) + ' seconds') +
      '</p><p class="hint">Elapsed time does not measure downtime. Missed checks cannot establish how many transfers were missed.</p></section>';
  }

  function outageSummary(summary, page = 1) {
    if (!summary || !Array.isArray(summary.attention)) return '';
    const labels = new Map([['gap_reported', 'Coverage gap'], ['check_failed', 'Check failed'], ['overdue', 'Overdue']]);
    const counts = summary.counts || {};
    const rows = summary.attention.map(item => '<li>' + esc(item.network) + ' · ' + esc(item.address) +
      ' · ' + (labels.get(item.status) || 'Unknown') + '</li>').join('');
    return '<p><b>Your watches · Page ' + esc(page) + '</b> · ' + esc(summary.assessed) + ' assessed · ' + summary.attention.length +
      (summary.attention.length === 1 ? ' needs attention · ' : ' need attention · ') + esc(counts.unknown ?? 0) + ' unknown · ' + esc(counts.disabled ?? 0) + ' disabled</p>' +
      (summary.truncated ? '<p>More watches are available. Counts cover this page only.</p>' : '') +
      (page > 1 ? '<button type="button" class="secondary" data-impact-back>Previous watches</button> ' : '') +
      (summary.truncated && summary.next_watch ? '<button type="button" class="secondary" data-impact-next>Next watches</button>' : '') +
      (rows ? '<details><summary>Review affected watches</summary><ul>' + rows + '</ul></details>' : '');
  }

  function renderHealth(data) {
    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      return '<div class="message error" role="alert">Monitoring health is unavailable because the API returned no health record.</div>';
    }
    const estimate = data.next_check_is_estimate === true;
    const rows = [
      ['Last check', unavailable(data.last_check_at)],
      ['Last attempt', unavailable(data.last_attempt_at)],
      ['Last successful check', unavailable(data.last_success_at)],
      ['Next check', timestamp(data.next_check_at, estimate)],
      ['Check state', checkLabels[data.check_state] || unavailable(data.check_state)],
      ['Missed runs', typeof data.missed_runs === 'number' && Number.isFinite(data.missed_runs)
        ? String(data.missed_runs) : 'Unavailable (not returned)'],
      ['Retry state', retryLabels[data.retry_state] || unavailable(data.retry_state)],
      ['Retry after', timestamp(data.retry_after, estimate)],
      ['Observed alert delay', typeof data.last_alert_delay_seconds === 'number' &&
        Number.isFinite(data.last_alert_delay_seconds)
          ? data.last_alert_delay_seconds + ' seconds' : 'Unavailable (not measured)'],
      ['Delay measured at', unavailable(data.last_alert_delay_measured_at)]
    ];
    const table = '<div class="tablewrap"><table><tbody>' + rows.map(([name, value]) =>
      '<tr><th scope="row">' + esc(name) + '</th><td>' + esc(value) + '</td></tr>').join('') +
      '</tbody></table></div>';
    let failure = '';
    if (data.failure && typeof data.failure === 'object' && !Array.isArray(data.failure)) {
      failure = '<div class="message error"><b>Last failure</b><p>' +
        esc(data.failure.summary || 'Failure summary unavailable') + '</p>' + (data.failure.advice ? '<p>' + esc(data.failure.advice) + '</p>' : '') + '<p class="hint">' +
        esc(data.failure.code || 'Failure code unavailable') + ' · ' +
        esc(data.failure.recorded_at || 'Recorded time unavailable') + '</p></div>';
    }
    const basis = data.last_alert_delay_basis
      ? '<p class="hint">Delay basis: ' + esc(data.last_alert_delay_basis) + '</p>'
      : '<p class="hint">Alert-delay measurement basis was not returned.</p>';
    return impactHtml(data.outage_impact) + table + failure + basis +
      '<p class="notice">The next check is a polling-cycle estimate; watches are processed sequentially and may run later. Alert delay is source-reported transfer time to AMLPro alert insertion; provider indexing delay and source timestamp quality affect it. This panel does not claim a pure detection-latency measurement or real-time streaming.</p>';
  }

  function renderHealthState(state, data) {
    if (state === 'loading') return '<p class="hint" role="status">Loading per-watch health…</p>';
    if (state === 'error') return '<div class="message error" role="alert">Health details could not be loaded for this watch. Retry when the monitoring API is available.</div>';
    if (state === 'success') return '<p class="hint" role="status">Health response received for this watch.</p>' + renderHealth(data);
    return '<div class="message error" role="alert">Health state is unavailable.</div>';
  }

  function install() {
    const table = document.getElementById('wlTable');
    if (!table) return;

    const addPanels = () => {
      table.querySelectorAll('[data-wlrules]').forEach(rulesButton => {
        const id = rulesButton.dataset.wlrules;
        const cell = rulesButton.closest('td');
        if (!id || !cell || cell.querySelector('[data-watch-health-panel]')) return;
        const details = document.createElement('details');
        details.dataset.watchHealthPanel = id;
        details.className = 'watch-health-panel mt';
        const summary = document.createElement('summary');
        summary.className = 'btn secondary';
        summary.textContent = 'Monitoring health';
        const content = document.createElement('div');
        content.className = 'mt';
        content.dataset.watchHealthContent = '';
        content.innerHTML = '<p class="hint">Open to load this watch’s health.</p>';
        const refresh = document.createElement('button');
        refresh.type = 'button';
        refresh.className = 'btn secondary mt';
        refresh.textContent = 'Refresh health';
        refresh.hidden = true;
        details.append(summary, content, refresh);
        cell.appendChild(details);
        let loading = false;
        const load = async () => {
          if (loading) return;
          loading = true;
          refresh.disabled = true;
          refresh.hidden = false;
          content.innerHTML = renderHealthState('loading');
          try {
            const result = await api(healthUrl(id));
            content.innerHTML = renderHealthState('success', result);
          } catch (error) {
            content.innerHTML = renderHealthState('error');
          } finally {
            loading = false;
            refresh.disabled = false;
          }
        };
        details.addEventListener('toggle', () => { if (details.open && !refresh.dataset.loaded) { refresh.dataset.loaded = 'true'; load(); } });
        refresh.addEventListener('click', event => {
          event.preventDefault();
          event.stopPropagation();
          load();
        });
      });
    };
    if (typeof MutationObserver === 'function') {
      new MutationObserver(addPanels).observe(table, {childList: true, subtree: true});
    }
    addPanels();
  }

  globalThis.monitoringHealthUi = {healthUrl, outageSummary, renderHealth, renderHealthState, install};
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, {once: true});
    else install();
  }
}());
