// AMLPro: monitoring rules, alerts and notification preferences (Watchlist page).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let rulesFor = null, alertCursor = null, alertCursorStack = [], alertHasMore = false;
  const sevClass = s => s === 'critical' || s === 'high' ? 'b-bad' : s === 'medium' ? 'b-warn' : 'b-ok';

  async function loadStatus() {
    try {
      const s = await api('/api/v1/monitoring/status');
      $('monStatus').textContent = (s.background_job ? `Automatic checks every ${s.interval_minutes} min` : 'Automatic checks are off') +
        (s.last_run_at ? ` · last run ${fmtTime(s.last_run_at)}` : '');
      $('monCoverage').textContent = s.coverage;
    } catch (err) { $('monStatus').textContent = err.message; }
  }

  async function loadAlerts(reset = false) {
    try {
      if (reset) { alertCursor = null; alertCursorStack = []; }
      const st = $('alStatus').value;
      const params = new URLSearchParams({limit: '50'});
      if (st) params.set('status', st);
      if (alertCursor) params.set('cursor', alertCursor);
      const d = await api('/api/v1/monitoring/alerts?' + params.toString());
      alertHasMore = !!d.has_more;
      $('alPagination').innerHTML = '<button class="btn secondary" type="button" id="alPrev" ' +
        (alertCursorStack.length ? '' : 'disabled') + '>Previous</button><span class="hint">Page ' +
        (alertCursorStack.length + 1) + '</span><button class="btn secondary" type="button" id="alNext" ' +
        (alertHasMore ? '' : 'disabled') + '>Next</button>';
      const me = signedInUser && signedInUser.email;
      $('alTable').innerHTML = d.items.length ? table(['Raised', 'Severity', 'Alert', 'Address', 'Transaction', 'Status', 'Actions'], d.items.map(a => [
        e(fmtTime(a.created_at)), `<span class="badge ${sevClass(a.severity)}">${e(a.severity)}</span>`,
        `${e(a.title)}<details><summary class="hint">Details</summary><pre class="message" style="max-height:200px;overflow:auto">${e(JSON.stringify(a.details, null, 2))}</pre></details>`,
        addrLink(a.network, a.address), a.tx_hash && a.tx_hash !== 'self' ? txLink(a.network, a.tx_hash) : '—',
        e(a.status) + (a.case_id ? `<br><span class="hint">case ${e(a.case_id)}</span>` : ''),
        `<div class="formrow">` +
          (a.status === 'open' ? `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="acknowledged">Acknowledge</button>` : '') +
          (a.status !== 'resolved' ? `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="resolved">Resolve</button>` :
            `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="open">Reopen</button>`) +
          `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="assign">Assign…</button>` +
          (a.case_id ? `<button class="btn secondary" type="button" data-open-alert-case="${e(a.case_id)}">Open case</button>` :
            `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="case">Create case</button>`) + '</div>'])) : '<div class="empty">No alerts on this page</div>';
      $('alPrev').addEventListener('click', () => {
        alertCursor = alertCursorStack.pop() || null;
        loadAlerts();
      });
      $('alNext').addEventListener('click', () => {
        if (!d.next_cursor) return;
        alertCursorStack.push(alertCursor);
        alertCursor = d.next_cursor;
        loadAlerts();
      });
    } catch (err) { $('alTable').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function alertAction(id, act) {
    try {
      if (act === 'case') {
        const r = await api(`/api/v1/monitoring/alerts/${id}/case`, {method: 'POST'});
        notify(`Case ${r.case_id} created from the alert.`, 'success');
      } else if (act === 'assign') {
        const admin = signedInUser.role === 'super_admin';
        const email = prompt(admin ? 'Assign to (user email, empty to unassign):' : 'Assign to yourself? Enter your email to confirm (empty to unassign):', admin ? '' : signedInUser.email);
        if (email === null) return;
        await api(`/api/v1/monitoring/alerts/${id}`, {method: 'PATCH', body: JSON.stringify({assigned_to: email})});
      } else {
        await api(`/api/v1/monitoring/alerts/${id}`, {method: 'PATCH', body: JSON.stringify({status: act})});
      }
      loadAlerts();
    } catch (err) { notify(err.message, 'error'); }
  }

  async function openRules(id, address) {
    try {
      const r = await api('/api/v1/monitoring/rules/' + id);
      rulesFor = id;
      $('monRulesFor').textContent = address;
      $('mrEnabled').checked = !!r.enabled; $('mrDirection').value = r.direction; $('mrThreshold').value = r.large_threshold || '';
      $('monFreshness').textContent = r.last_success_at
        ? 'Last successful check: ' + fmtTime(r.last_success_at) + (r.last_error ? ' · Latest attempt failed: ' + r.last_error : '')
        : (r.last_error ? 'No successful check yet · Latest attempt failed: ' + r.last_error : 'No successful check recorded yet');
      $('mrAssets').value = r.assets || ''; $('mrSanctions').checked = !!r.alert_sanctions; $('mrHighRisk').checked = !!r.alert_high_risk;
      $('mrNewCp').checked = !!r.alert_new_counterparty; $('mrActivity').checked = !!r.alert_activity;
      $('mrPending').checked = !!r.alert_pending;
      $('monRulesMsg').classList.add('hidden');
      $('monRulesCard').style.display = 'block';
      $('monRulesCard').scrollIntoView({behavior: 'smooth'});
    } catch (err) { notify(err.message, 'error'); }
  }

  async function saveRules(ev) {
    ev.preventDefault();
    if (!rulesFor) return;
    try {
      await api('/api/v1/monitoring/rules/' + rulesFor, {method: 'PUT', body: JSON.stringify({
        enabled: $('mrEnabled').checked, direction: $('mrDirection').value, large_threshold: $('mrThreshold').value.trim() || null,
        assets: $('mrAssets').value.trim(), alert_sanctions: $('mrSanctions').checked, alert_high_risk: $('mrHighRisk').checked,
        alert_new_counterparty: $('mrNewCp').checked, alert_activity: $('mrActivity').checked,
        alert_pending: $('mrPending').checked})});
      msg($('monRulesMsg'), 'Rules saved.', 'success');
    } catch (err) { msg($('monRulesMsg'), err.message, 'error'); }
  }

  async function runNow() {
    const b = $('monRun'); b.disabled = true; b.textContent = 'Checking…';
    try {
      const r = await api('/api/v1/monitoring/run', {method: 'POST'});
      const summary = [`${r.checked} address(es) checked`, `${r.alerts} new alert(s)`];
      if (r.errors) summary.push(`${r.errors} could not be checked`);
      if (r.coverage_gaps) summary.push(`${r.coverage_gaps} with incomplete history`);
      notify(summary.join(' · '), r.alerts || r.errors || r.coverage_gaps ? 'error' : 'success');
    } catch (err) { notify(err.message, 'error'); }
    finally { b.disabled = false; b.textContent = 'Check now'; loadAlerts(); loadStatus(); }
  }

  async function loadPrefs() {
    try {
      const p = await api('/api/v1/monitoring/preferences');
      $('npEmail').checked = p.email_enabled; $('npSeverity').value = p.min_severity; $('npNote').textContent = p.note;
    } catch (err) { $('npNote').textContent = err.message; }
  }

  async function savePrefs(ev) {
    ev.preventDefault();
    try {
      const p = await api('/api/v1/monitoring/preferences', {method: 'PUT', body: JSON.stringify({email_enabled: $('npEmail').checked, min_severity: $('npSeverity').value})});
      $('npNote').textContent = 'Saved. ' + p.note;
    } catch (err) { notify(err.message, 'error'); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('alTable').addEventListener('click', ev => {
      const linked = ev.target.closest('[data-open-alert-case]');
      if (linked) {
        location.hash = '#cases';
        $('caseDetail').classList.add('hidden');
        openCase(linked.dataset.openAlertCase);
        return;
      }
      const action = ev.target.closest('[data-al]');
      if (action) alertAction(action.dataset.al, action.dataset.act);
    });
    $('wlTable').addEventListener('click', ev => { const b = ev.target.closest('[data-wlrules]'); if (b) openRules(b.dataset.wlrules, b.dataset.addr); });
    $('monRulesForm').addEventListener('submit', saveRules);
    $('monRun').addEventListener('click', runNow);
    $('alStatus').addEventListener('change', () => loadAlerts(true));
    $('npForm').addEventListener('submit', savePrefs);
    const onPage = () => { if ((location.hash || '').slice(1) === 'watchlist' && signedInUser) { loadStatus(); loadAlerts(); loadPrefs(); if (window.loadAlertChannels) window.loadAlertChannels(); } };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
})();
