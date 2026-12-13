// AMLPro: monitoring rules, alerts and notification preferences (Watchlist page).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let rulesFor = null, alertCursor = null, alertCursorStack = [], alertHasMore = false, assignees = null;
  let groupAlerts = false, currentAlertItems = [];
  // Plain-language reason for "flagged funds arrived" alerts (S6.6), shown above the raw details.
  function flaggedSummary(a) {
    const d = a.details || {};
    const why = list => (list || []).map(x => `${e(x.source)}: ${e(x.reason)}` + (x.case_id ? ` (case ${e(x.case_id)})` : '')).join('; ');
    if (a.alert_type === 'flagged_inflow') return `<div class="hint">Sender is flagged — ${why(d.flagged)}</div>`;
    if (a.alert_type === 'flagged_inflow_indirect' && d.exposure) {
      const x = d.exposure;
      return `<div class="hint">Path: ${addrLink(a.network, x.flagged_source)} → ${addrLink(a.network, d.counterparty)} → watched address. ` +
        `Flagged because ${why(x.reasons)}.</div><div class="hint">${e(x.note)}</div>`;
    }
    return '';
  }
  const sevClass = s => s === 'critical' || s === 'high' ? 'b-bad' : s === 'medium' ? 'b-warn' : 'b-ok';

  async function loadStatus() {
    try {
      const s = await api('/api/v1/monitoring/status');
      $('monStatus').textContent = (s.background_job ? `Automatic checks every ${s.interval_minutes} min` : 'Automatic checks are off') +
        (s.last_run_at ? ` · last run ${fmtTime(s.last_run_at)}` : '');
      $('monCoverage').textContent = s.coverage;
    } catch (err) { $('monStatus').textContent = err.message; }
  }

  function alertRow(a) {
    return [
      e(fmtTime(a.created_at)), `<span class="badge ${sevClass(a.severity)}">${e(a.severity)}</span>`,
      `${e(a.title)}${flaggedSummary(a)}<details><summary class="hint">Details</summary><pre class="message" style="max-height:200px;overflow:auto">${e(JSON.stringify(a.details, null, 2))}</pre></details>` +
        `<div class="al-comments hidden" data-alc="${e(a.id)}"></div>`,
      addrLink(a.network, a.address), a.tx_hash && a.tx_hash !== 'self' ? txLink(a.network, a.tx_hash) : '—',
      e(a.status) + (a.case_id ? `<br><span class="hint">case ${e(a.case_id)}</span>` : ''),
      assigneeSelect(a),
      `<div class="formrow">` +
        (a.status === 'open' ? `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="acknowledged">Acknowledge</button>` : '') +
        (a.status !== 'resolved' ? `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="resolved">Resolve</button>` :
          `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="open">Reopen</button>`) +
        `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="comments">Comments (${Number(a.comment_count || 0)})</button>` +
        (a.case_id ? `<button class="btn secondary" type="button" data-open-alert-case="${e(a.case_id)}">Open case</button>` :
          `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="case">Create case</button>`) + '</div>'
    ];
  }

  function alertGroups(items) {
    const severityRank = {low: 1, medium: 2, high: 3, critical: 4};
    const groups = new Map();
    items.forEach((alert, index) => {
      const watch = typeof alert.watch_id === 'string' && alert.watch_id ? alert.watch_id : `unavailable:${alert.id || index}`;
      const rule = typeof alert.alert_type === 'string' && alert.alert_type ? alert.alert_type : `unavailable:${alert.id || index}`;
      const key = `${watch}\u0000${rule}`;
      if (!groups.has(key)) groups.set(key, {watch, rule, items: [], severity: 0, newest: 0});
      const group = groups.get(key);
      group.items.push(alert);
      group.severity = Math.max(group.severity, severityRank[alert.severity] || 0);
      const parsed = Date.parse(alert.created_at || '');
      if (Number.isFinite(parsed)) group.newest = Math.max(group.newest, parsed);
    });
    return [...groups.values()].sort((a, b) => b.severity - a.severity || b.newest - a.newest);
  }

  function renderAlertRows(items) {
    currentAlertItems = Array.isArray(items) ? items : [];
    const groups = groupAlerts ? alertGroups(currentAlertItems) : currentAlertItems.map((item, index) => ({
      watch: '', rule: '', items: [item], severity: 0, newest: 0, index
    }));
    const rows = [];
    groups.forEach(group => {
      if (groupAlerts) rows.push([
        `<strong>${group.items.length} alert${group.items.length === 1 ? '' : 's'}</strong> · watch ${e(group.watch)} · rule ${e(group.rule)} · highest server severity ${e(group.items.reduce((best, item) => ( {low:1,medium:2,high:3,critical:4}[item.severity] || 0) > ({low:1,medium:2,high:3,critical:4}[best] || 0) ? item.severity : best, 'low'))}`,
        '', '', '', '', '', '', ''
      ]);
      group.items.forEach(alert => rows.push(alertRow(alert)));
    });
    const toggle = `<div class="formrow" style="margin-bottom:8px"><button class="btn secondary" type="button" data-group-alerts aria-pressed="${groupAlerts ? 'true' : 'false'}">${groupAlerts ? 'Show individual alerts' : 'Group current page by watch and rule'}</button><span class="hint">Grouping covers only this loaded page. Severity is supplied by the alert API; no additional priority score is calculated.</span></div>`;
    $('alTable').innerHTML = toggle + (rows.length ? table(['Raised', 'Severity', 'Alert', 'Address', 'Transaction', 'Status', 'Owner', 'Actions'], rows) : '<div class="empty">No alerts on this page</div>');
  }
  // A link in an alert email (?alert=<id>#watchlist) opens that one alert with its actions (acknowledge, assign,
  // comment, create or open its case). "Show all alerts" returns to the normal list.
  let focusAlert = /^[0-9a-f-]{36}$/i.test(new URLSearchParams(location.search).get('alert') || '') ? new URLSearchParams(location.search).get('alert') : null;
  async function loadAlerts(reset = false) {
    try {
      if (focusAlert) {
        let one;
        try { one = await api('/api/v1/monitoring/alerts/' + encodeURIComponent(focusAlert)); } catch (err) { one = null; }
        $('alPagination').innerHTML = '<span class="hint">' + (one ? 'Showing the alert from your email.' : 'That alert was not found or is not yours.') +
          '</span> <button class="btn secondary" type="button" id="alShowAll">Show all alerts</button>';
        $('alShowAll').addEventListener('click', () => {
          focusAlert = null; history.replaceState(null, '', location.pathname + location.hash); loadAlerts(true);
        });
        if (one) { renderAlertRows([one]); const row = $('alTable'); if (row) row.scrollIntoView({block: 'start'}); }
        else $('alTable').innerHTML = '<div class="empty">No alert to show</div>';
        return;
      }
      if (reset) { alertCursor = null; alertCursorStack = []; }
      const st = $('alStatus').value;
      const params = new URLSearchParams({limit: '50'});
      if (st) params.set('status', st);
      if ($('alSeverity').value) params.set('severity', $('alSeverity').value);
      if ($('alAssigned').value) params.set('assigned', $('alAssigned').value);
      if (!assignees) { try { assignees = (await api('/api/v1/monitoring/assignees')).items || []; } catch { assignees = []; } }
      if (alertCursor) params.set('cursor', alertCursor);
      const d = await api('/api/v1/monitoring/alerts?' + params.toString());
      alertHasMore = !!d.has_more;
      $('alPagination').innerHTML = '<button class="btn secondary" type="button" id="alPrev" ' +
        (alertCursorStack.length ? '' : 'disabled') + '>Previous</button><span class="hint">Page ' +
        (alertCursorStack.length + 1) + '</span><button class="btn secondary" type="button" id="alNext" ' +
        (alertHasMore ? '' : 'disabled') + '>Next</button>';
      renderAlertRows(d.items);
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

  function assigneeSelect(a) {
    const current = a.assignee_email || '';
    const list = (assignees || []).slice();
    if (current && !list.some(x => x.email === current)) list.push({email: current});
    return `<select class="field al-assign" data-assign="${e(a.id)}" aria-label="Assign alert">` +
      `<option value=""${current ? '' : ' selected'}>Unassigned</option>` +
      list.map(x => `<option value="${e(x.email)}"${x.email === current ? ' selected' : ''}>${e(x.self ? 'Me (' + x.email + ')' : x.email)}</option>`).join('') +
      '</select>';
  }

  function commentsHtml(id, items) {
    return (items.length ? items.map(c => `<div class="al-comment"><b>${e(c.author)}</b> <span class="hint">${e(fmtTime(c.created_at))}</span><div>${e(c.body)}</div></div>`).join('')
      : '<p class="hint">No comments yet.</p>') +
      `<form class="formrow" data-alc-form="${e(id)}"><input class="field" name="body" maxlength="2000" placeholder="Add a comment (what you checked, decision, next step)" aria-label="Comment" style="flex:1;min-width:220px"><button class="btn secondary" type="submit">Add</button></form>`;
  }

  async function toggleComments(id) {
    const box = document.querySelector(`[data-alc="${CSS.escape(id)}"]`);
    if (!box) return;
    if (!box.classList.contains('hidden')) { box.classList.add('hidden'); return; }
    box.classList.remove('hidden');
    box.innerHTML = '<p class="hint">Loading comments…</p>';
    try { box.innerHTML = commentsHtml(id, (await api(`/api/v1/monitoring/alerts/${id}/comments`)).items || []); }
    catch (err) { box.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function addComment(form) {
    const id = form.dataset.alcForm, input = form.elements.body, body = (input.value || '').trim();
    if (!body) return;
    try {
      const d = await api(`/api/v1/monitoring/alerts/${id}/comments`, {method: 'POST', body: JSON.stringify({body})});
      form.parentElement.innerHTML = commentsHtml(id, d.items || []);
      const btn = document.querySelector(`[data-al="${CSS.escape(id)}"][data-act="comments"]`);
      if (btn) btn.textContent = `Comments (${(d.items || []).length})`;
    } catch (err) { notify(err.message, 'error'); }
  }

  async function assignAlert(id, email) {
    try {
      await api(`/api/v1/monitoring/alerts/${id}`, {method: 'PATCH', body: JSON.stringify({assigned_to: email})});
      notify(email ? `Alert assigned to ${email}.` : 'Alert unassigned.', 'success');
    } catch (err) { notify(err.message, 'error'); loadAlerts(); }
  }

  async function alertAction(id, act) {
    if (act === 'comments') return toggleComments(id);
    try {
      if (act === 'case') {
        const r = await api(`/api/v1/monitoring/alerts/${id}/case`, {method: 'POST'});
        notify(`Case ${r.case_id} created from the alert.`, 'success');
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
      $('mrFlagged').checked = r.alert_flagged_inflow !== 0 && r.alert_flagged_inflow !== false; $('mrFlaggedHop').checked = !!r.alert_flagged_hop;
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
        alert_pending: $('mrPending').checked, alert_flagged_inflow: $('mrFlagged').checked,
        alert_flagged_hop: $('mrFlaggedHop').checked})});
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
      const groupToggle = ev.target.closest('[data-group-alerts]');
      if (groupToggle) { groupAlerts = !groupAlerts; renderAlertRows(currentAlertItems); return; }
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
    $('alTable').addEventListener('change', ev => {
      const sel = ev.target.closest && ev.target.closest('[data-assign]');
      if (sel) assignAlert(sel.dataset.assign, sel.value);
    });
    $('alTable').addEventListener('submit', ev => {
      const form = ev.target.closest && ev.target.closest('[data-alc-form]');
      if (form) { ev.preventDefault(); addComment(form); }
    });
    $('alSeverity').addEventListener('change', () => loadAlerts(true));
    $('alAssigned').addEventListener('change', () => loadAlerts(true));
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
