// AMLPro: Super Admin control centre (read-only overview; changes happen on the linked pages).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const label = k => k.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
  const stat = (name, value, note, warn) => `<div class="card"><div class="statlabel">${e(name)}</div><div class="statvalue" style="${warn ? 'color:var(--amber)' : ''}">${e(value)}</div><div class="statnote">${e(note || '')}</div></div>`;
  const kv = obj => table(['Item', 'Value'], Object.entries(obj).map(([k, v]) => [e(label(k)), e(v === null || v === undefined ? '—' : v)]));

  // S11.7.01: free-tier quota exhaustion and paused provider hosts, from AMLPro's own records.
  function providerLimitsHtml(pl) {
    if (!pl) return '';
    const alerts = Array.isArray(pl.alerts) ? pl.alerts : [];
    const cls = level => level === 'exhausted' ? 'message error' : level === 'warning' ? 'notice' : 'message';
    return '<h3>Provider limits · last ' + e(pl.window_hours || 24) + ' hours</h3>' +
      (pl.error ? '<div class="message error">Provider limit records unavailable (' + e(pl.error) + ').</div>' : '') +
      (alerts.length ? alerts.map(a => '<div class="' + cls(a.level) + '" role="status"><b>' + e(a.message) + '</b><br><small>' + e(a.advice) + '</small></div>').join('')
        : '<p class="hint">No provider refused requests or was paused in this period.</p>') +
      ((pl.hosts || []).length ? table(['Provider host', 'Rate-limited (min)', 'Paused (min)', 'Call ceiling (min)', 'Paused now'],
        pl.hosts.map(h => [e(h.host), e(h.rate_limited), e(h.circuit_open), e(h.budget_exhausted), h.circuit_open_now ? 'yes' : 'no'])) : '') +
      '<p class="hint">' + e(pl.note || '') + '</p>';
  }

  // S11.7.02: heavy-request admission on this worker (traces, exports, reports).
  function capacityHtml(c) {
    if (!c) return '';
    return '<h3>Heavy request capacity</h3><p>' + e(c.in_flight) + ' of ' + e(c.limit_per_worker) + ' running now · ' +
      e(c.admitted_since_start) + ' admitted · ' + e(c.refused_since_start) + ' refused as busy' +
      (c.last_refused_at ? ' (last ' + e(c.last_refused_at) + ')' : '') + '</p><p class="hint">' + e(c.note || '') + '</p>';
  }

  // S11.6.03: per alert type, analyst outcomes and time to resolve (90 days).
  function ruleEffectivenessHtml(r) {
    if (!r || !Array.isArray(r.items)) return '';
    const pct = v => v === null || v === undefined ? '—' : Math.round(v * 100) + '%';
    return '<h3>Alert rule effectiveness · last ' + e(r.days) + ' days</h3>' + (r.items.length ? table(
      ['Alert type', 'Raised', 'Confirmed', 'False positive', 'No outcome', 'False-positive rate', 'Median hours to resolve'],
      r.items.map(i => [e(i.alert_type.replace(/_/g, ' ')), e(i.raised), e(i.confirmed), e(i.false_positive), e(i.without_outcome),
        i.false_positive_rate === null ? '<span class="hint">' + e(i.rate_note) + '</span>' : e(pct(i.false_positive_rate)),
        e(i.median_hours_to_resolve === null ? '—' : i.median_hours_to_resolve)])) : '<p class="hint">No alerts in this window.</p>') +
      '<p class="hint">' + e(r.note || '') + '</p>';
  }

  // S11.6.02: every capacity limit with its effective value, the variable that changes it, and usage where measured.
  function capacityRegisterHtml(items) {
    if (!Array.isArray(items) || !items.length) return '';
    const fmt = (v, u) => u === 'bytes' && typeof v === 'number' ? (v >= 1073741824 ? (v / 1073741824).toFixed(1) + ' GiB' : (v / 1048576).toFixed(1) + ' MB') : v + ' ' + u;
    return '<h3>Capacity limits</h3>' + table(['Area', 'Limit', 'Value', 'Used', 'Set by'], items.map(i => [e(i.area), e(i.limit) + (i.note ? '<br><span class="hint">' + e(i.note) + '</span>' : ''),
      e(typeof i.value === 'number' ? fmt(i.value, i.unit) : i.value), i.used === null || i.used === undefined ? '—' : e(fmt(i.used, i.unit) + (i.used_percent !== undefined ? ' (' + i.used_percent + '%)' : '')),
      i.env ? '<code>' + e(i.env) + '</code>' : '—']));
  }

  // S6.12: measured time from an observed transfer to AMLPro's alert, per network.
  // Trouble that the Super Admins got an e-mail about and that is not over (S04-09).
  function noticesHtml(list) {
    return (list || []).length ? '<div class="message error" role="status"><b>Not working now</b><ul>' + list.map(n => '<li>' + e(n.subject) + ', since ' + e(n.began_at) + (n.sent ? '' : '. No e-mail was sent: no e-mail provider is set up, or it failed') + '</li>').join('') + '</ul></div>' : '';
  }
  // Messages about alerts that never arrived (M04-03). The alerts themselves are in the app.
  function failedHtml(f) {
    if (!f) return '';
    return '<h3>Alert messages that did not arrive</h3><p class="hint">' + e(f.failed) + ' failed for good, ' + e(f.waiting) + ' waiting to be sent or tried again. ' + e(f.note) + '</p>' +
      ((f.items || []).length ? table(['Last try', 'Alert', 'Severity', 'Channel', 'Owner', 'Tries', 'Result'], f.items.map(x => [e(x.last_attempt_at), e(x.title), e(x.severity), e([x.kind || 'removed channel', x.label].filter(Boolean).join(' · ')), e(x.owner || '—'), e(x.attempts), e(x.status)])) : '');
  }
  function latencyHtml(l) {
    if (!l) return '';
    const sec = v => v === null || v === undefined ? '—' : (v >= 120 ? (v / 60).toFixed(1) + ' min' : v + ' s');
    return '<h3>Alert delay · last ' + e(l.window_days) + ' days</h3>' +
      ((l.networks || []).length ? table(['Network', 'Measured alerts', 'Median', '90th percentile', '95th', '99th', 'Worst', 'Proposed target', 'Within target', 'Not measurable'],
        l.networks.map(n => [e(n.network), e(n.measured), e(sec(n.median_seconds)), e(sec(n.p90_seconds)), e(sec(n.p95_seconds)), e(sec(n.p99_seconds)), e(sec(n.max_seconds)), e(sec(n.target_seconds)), n.within_target_percent === null || n.within_target_percent === undefined ? '—' : e(n.within_target_percent) + '%', e(n.unmeasured)]))
        : '<p class="hint">No monitoring alerts in this period.</p>') + (l.target_note ? '<p class="hint">' + e(l.target_note) + '</p>' : '') +
      ((l.sources || []).length ? '<h4>By data source</h4>' + table(['Source', 'Measured alerts', 'Median', '95th percentile', '99th', 'Worst'], l.sources.map(s => [e(s.source), e(s.measured), e(sec(s.median_seconds)), e(sec(s.p95_seconds)), e(sec(s.p99_seconds)), e(sec(s.max_seconds))])) : '') +
      (l.steps ? '<h4>After the alert</h4>' + table(['Step', 'Measured', 'Median', '95th percentile'], Object.entries({alert_to_first_message: 'First message delivered', alert_to_acknowledged: 'Acknowledged', alert_to_resolved: 'Resolved'}).map(([k, name]) => [e(name), e(l.steps[k].measured), e(sec(l.steps[k].median_seconds)), e(sec(l.steps[k].p95_seconds))])) : '') +
      (l.workload ? '<h4>Work that waits</h4>' + table(['Measure', 'Count', 'Median', '95th percentile'], [
        ['Alerts for one person on one day', e(l.workload.alerts_per_person_and_day.days_with_alerts) + ' person-days', e(l.workload.alerts_per_person_and_day.median ?? '—'), e(l.workload.alerts_per_person_and_day.p95 ?? '—')],
        ['Age of open alerts, in hours', e(l.workload.open_alert_age_hours.open) + ' open', e(l.workload.open_alert_age_hours.median ?? '—'), e(l.workload.open_alert_age_hours.p95 ?? '—')]]) : '') +
      '<p class="hint">' + e(l.basis || '') + '. ' + e(l.note || '') + '</p>';
  }

  async function load() {
    if (!(signedInUser && signedInUser.role === 'super_admin')) return;
    try {
      const d = await api('/api/v1/admin/overview');
      const a = d.accounts, b = d.backups, al = d.monitoring.alerts || {};
      $('ccGenerated').textContent = `${d.statement} Generated ${fmtTime(d.generated_at)}.`;
      $('ccStats').innerHTML =
        stat('Investigators', a.investigators, `${a.active} active · ${a.suspended} suspended · ${a.active_sessions} sessions`) +
        stat('Super Admin MFA', a.super_admin_mfa ? 'ON' : 'OFF', `exactly ${a.super_admins} Super Admin (enforced)`, !a.super_admin_mfa) +
        stat('Open alerts', al.open || 0, `${al.acknowledged || 0} acknowledged · checks every ${d.monitoring.interval_minutes || '—'} min`, (al.open || 0) > 0) +
        stat('Last backup', b.latest ? (b.latest_age_days === 0 ? 'today' : `${b.latest_age_days} day(s) ago`) : 'none', b.warning || b.folder, !!b.warning);
      const quota = d.monthly_quota_usage;
      const quotaRows = Object.entries(quota.metrics).flatMap(([metric, v]) => [
        [label(metric) + ' consumed', v.consumed],
        [label(metric) + ' in progress', v.reserved]
      ]);
      $('ccUsage').innerHTML = '<h3>Monthly quota usage · ' + e(quota.period) + '</h3>' +
        table(['Quota metric', 'Count'], quotaRows.map(([k, v]) => [e(k), e(v)])) +
        '<p class="hint">Consumed and active reservations are counted from the quota ledger; released searches are excluded.</p>' +
        '<h3>Operational activity · last 30 days</h3>' + kv(d.usage_last_30_days) +
        '<p class="hint">Most active users</p>' +
        table(['User', 'Investigation requests'], d.top_users_last_30_days.map(u => [e(u.email), e(u.requests)]));
      const sec = d.security_last_7_days;
      $('ccSecurity').innerHTML = table(['Event', 'Outcome', 'Count'], sec.counts.map(c => [e(c.action), e(c.outcome), e(c.n)])) +
        '<p class="hint">Latest</p>' + table(['Time', 'Event', 'Who / target', 'IP'], sec.recent.slice(0, 10).map(r => [e(fmtTime(r.created_at)), e(r.action + ' · ' + r.outcome),
          e(r.actor_email || r.target_id || '—'), e(r.ip || '—')]));
      const n = d.networks, s = d.sanctions;
      $('ccData').innerHTML = kv({networks: n.total, ...Object.fromEntries(Object.entries(n.by_status).map(([k, v]) => ['status ' + k, v])),
        last_network_check: n.last_checked_at ? fmtTime(n.last_checked_at) : 'never',
        sanctions_addresses: s.active_addresses, sanctions_last_update: s.last_successful_update ? fmtTime(s.last_successful_update.retrieved_at) : 'never',
        sanctions_data_stale: s.stale ? 'yes — update from OFAC' : 'no', audit_entries: d.audit.entries,
        last_audit_checkpoint: d.audit.last_checkpoint_at ? fmtTime(d.audit.last_checkpoint_at) : 'none'}) +
        '<p class="hint"><a class="link" href="#sanctions">Sanctions data →</a></p>';
      $('ccLimits').innerHTML = noticesHtml(d.notices) + providerLimitsHtml(d.provider_limits) + capacityHtml(d.capacity) + latencyHtml(d.alert_latency) + failedHtml(d.failed_deliveries);
      $('ccRegister').innerHTML = capacityRegisterHtml(d.capacity_register); $('ccRules').innerHTML = ruleEffectivenessHtml(d.rule_effectiveness);
      $('ccBackup').innerHTML = kv({backup_folder: b.folder, backups_found: b.found,
        latest_backup: b.latest ? `${b.latest.name} (${fmtTime(b.latest.created_at)}, integrity ${b.latest.integrity}, audit chain ${b.latest.audit_chain_valid ? 'valid' : 'not verified'})` : 'none',
        ...d.retention}) + `<p class="hint">${e(b.note)} Create a backup on the server with: py start_amlpro.py backup</p>`;
      const er = d.errors_last_7_days;
      $('ccErrors').innerHTML = `<p>${er.count} unhandled error(s) in the last 7 days.</p>` +
        table(['Time', 'Request', 'Path', 'Type'], er.recent.map(x => [e(fmtTime(x.created_at)), `<span class="mono">${e(short(x.request_id))}</span>`, e(x.method + ' ' + x.path), e(x.error_type)]));
      const c = d.configuration;
      $('ccConfig').innerHTML = `<p>Environment: <b>${e(c.environment)}</b></p>` +
        (c.errors.length ? c.errors.map(x => `<div class="message error">${e(x)}</div>`).join('') : '') +
        (c.warnings.length ? c.warnings.map(x => `<div class="message">${e(x)}</div>`).join('') : '<p class="hint">No configuration warnings.</p>') +
        table(['Limit', 'Value', 'Default'], d.quotas_and_limits.map(q => [e(q.description), e(q.value), e(q.default)]));
    } catch (err) { $('ccStats').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  // S11.5.01: who holds open work now. Not a performance rating.
  function workloadHtml(d) {
    const cols = [['Open cases', 'open_cases'], ['Waiting for review', 'pending_review'], ['High priority', 'high_priority_cases'], ['Open tasks', 'open_tasks'], ['Overdue tasks', 'overdue_tasks'], ['Open alerts', 'open_alerts'], ['Overdue alerts', 'overdue_alerts']];
    const cells = p => cols.map(([, k]) => (k.startsWith('overdue') && p[k] ? `<b>${e(p[k])}</b>` : e(p[k])));
    return table(['Person', ...cols.map(c => c[0])], d.people.map(p => [e(p.name || p.email), ...cells(p)]).concat(d.unassigned ? [['<i>No current holder</i>', ...cells(d.unassigned)]] : [])) +
      (d.unattended.length ? `<div class="message error">Open work is held by ${e(d.unattended.length)} account(s) that can no longer sign in: ${d.unattended.map(p => e(p.name || p.email)).join(', ')}. Reassign it.</div>` : '') + `<p class="hint">${e(d.note)}</p>`;
  }
  async function loadWorkload() {
    const box = $('ccWorkload');
    if (!box) return;
    try { box.innerHTML = workloadHtml(await api('/api/v1/admin/workload')); }
    catch (err) { box.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  // S11.9.05: organisation totals from case records; never a figure per person.
  function throughputHtml(d) {
    const t = d.time_to_close, o = d.open_now, days = v => `${e(v)} day${v === 1 ? '' : 's'}`;
    return `<div class="tablewrap">${table(['Month', 'Opened', 'Closed'], d.months.map(m => [e(m.month), e(m.opened), e(m.closed)]))}</div>` +
      `<p>Time to close: ` + (t.median_days == null ? `${e(t.cases)} case${t.cases === 1 ? '' : 's'} closed since ${e(d.from_month)}; at least ${e(t.minimum_cases)} are needed for a figure.`
        : `<b>${days(t.median_days)}</b> is the middle value of ${e(t.cases)} cases closed since ${e(d.from_month)} (shortest ${days(t.shortest_days)}, longest ${days(t.longest_days)}).`) + '</p>' +
      `<h3 style="font-size:14px">Open now: ${e(o.total)}, of which ${e(o.waiting_for_review)} wait for review</h3><div class="tablewrap">${table(['Age since opening', 'Open cases'], o.by_age.map(a => [e(a.age), e(a.cases)]).concat(o.unknown_age ? [['opening date not usable', e(o.unknown_age)]] : []))}</div>` +
      (d.closed_without_usable_dates ? `<p class="hint">${e(d.closed_without_usable_dates)} closed case(s) have no usable dates and are not in the time to close.</p>` : '') +
      (d.few_people ? '<p class="hint"><b>Fewer than three investigators are active, so these totals still describe individual people. Do not use them to judge anyone.</b></p>' : '') + `<p class="hint">${e(d.note)}</p>`;
  }
  // S11.9.04: counts only; no money, no time saved.
  function statementHtml(d) {
    if (!d.available) return `<p><b>No statement for ${e(d.month)}.</b> ${d.first_record_at ? 'The first record is from ' + e(fmtTime(d.first_record_at)) + '.' : 'There are no records yet.'} This does not mean that nothing was done.</p>`;
    return (d.unfinished ? '<p><b>This month is not finished.</b></p>' : '') + (d.partly_recorded ? `<p><b>Recording began on ${e(fmtTime(d.first_record_at))}, so earlier work of this month is missing.</b></p>` : '') +
      `<div class="tablewrap">${table(['Area', 'What', 'Count'], d.lines.map((l, i) => [i && d.lines[i - 1].group === l.group ? '' : `<b>${e(l.group)}</b>`, e(l.name), e(l.count)]))}</div><p class="hint">${e(d.note)}</p>`;
  }
  // S6.17.03
  function leadHtml(d) {
    if (!d.items.length) return `<p>Not enough data: no wallet that you assessed or watched was later added to an official sanctions list.</p><p class="hint">${e(d.note)}</p>`;
    const range = i => i.days_at_least == null ? '—' : i.days_at_least === i.days_at_most ? e(i.days_at_least) : `${e(i.days_at_least)} to ${e(i.days_at_most)}`;
    return `<p>${e(d.wallets)} wallet${d.wallets === 1 ? '' : 's'} later listed. ` + (d.median_days_at_least == null ? `Not enough data for a middle value: at least ${e(d.minimum_for_median)} wallets with an earlier sign are needed.`
      : `Where you had an earlier sign, the middle value is <b>at least ${e(d.median_days_at_least)} days</b>.`) + '</p>' + `<div class="tablewrap">${table(['Result', 'Wallets'], Object.keys(d.states).map(s => [e(d.states[s]), e(d.counts[s])]))}</div>` +
      `<div class="tablewrap">${table(['Wallet', 'First own sign', 'Listing first seen', 'Days'], d.items.map(i => [`<span class="mono">${e(i.address)}</span><br><span class="hint">${e(i.network)}${i.entity_name ? ' · ' + e(i.entity_name) : ''}</span>`,
        i.first_sign ? `${e(i.first_sign)}<br><span class="hint">${e(fmtTime(i.first_sign_at))}</span>` : e(d.states[i.state] || i.state), `${e(fmtTime(i.listed_seen_at))}<br><span class="hint">${e(i.list)}</span>`, range(i)]))}</div>` +
      (d.partial ? '<p class="hint"><b>Only the newest 200 are listed.</b></p>' : '') + `<p class="hint">${e(d.note)}</p>`;
  }
  async function into(id, path, html) {
    if (!$(id)) return;
    try { $(id).innerHTML = html(await api(path)); }
    catch (err) { $(id).innerHTML = `<div class="message error">This part could not be loaded, so do not read it as empty. ${e(err.message)}</div>`; }
  }
  const loadLead = () => into('ccLead', '/api/v1/admin/designation-lead-times', leadHtml);
  function loadStatement() {
    if (!$('ccMonth')) return;
    const now = new Date().toISOString().slice(0, 7);
    $('ccMonth').max = now;
    if (!$('ccMonth').value) $('ccMonth').value = now;
    into('ccStatement', '/api/v1/admin/monthly-statement?month=' + encodeURIComponent($('ccMonth').value), statementHtml);
  }
  async function loadThroughput() {
    const box = $('ccThroughput');
    if (!box) return;
    try { box.innerHTML = throughputHtml(await api('/api/v1/admin/case-throughput')); }
    catch (err) { box.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function loadPlans() {
    try {
      const [d, users] = await Promise.all([
        api('/api/v1/admin/entitlements'), api('/api/v1/auth/users')
      ]);
      const investigators = users.items.filter(u => u.role === 'investigator');
      const active = investigators.filter(u => u.is_active);
      const assignments = new Map(d.assignments.map(a => [a.user_id, a.plan]));
      const planFor = u => assignments.get(u.id) || 'free';
      $('ccPlans').innerHTML = '<p class="hint">Billing enabled: no. Free is the default. Plan changes are audited and take effect immediately; do not assign a paid tier unless your organisation has approved it.</p>' +
        '<h3>Organisation seats</h3><p>Active investigator seats: ' + active.length + '</p>' +
        table(['Plan', 'Active seats', 'Wallet searches / month', 'Transaction searches / month', 'Reports in this plan', 'Action'],
          d.plans.map(p => [e(p.plan.toUpperCase()),
            active.filter(u => planFor(u) === p.plan).length,
            '<input class="field" type="number" min="0" max="10000000" step="1" data-plan-wallet="' + e(p.plan) + '" aria-label="Wallet searches a month, ' + e(p.plan) + ' plan" value="' + e(p.wallet_searches) + '">',
            '<input class="field" type="number" min="0" max="10000000" step="1" data-plan-tx="' + e(p.plan) + '" aria-label="Transaction searches a month, ' + e(p.plan) + ' plan" value="' + e(p.transaction_searches) + '">',
            reportRights('plan', p.plan, p.reports || {}, false),
            '<button class="btn secondary" type="button" data-plan-save="' + e(p.plan) + '">Save limits</button>'])) +
        '<h3>Investigator plan assignments</h3>' +
        '<p class="hint">Reports: a right decides who may download the Quick or the Advanced report. Findings stay visible on the screen for everybody. Changes hold at once and are audited.</p>' +
        table(['Investigator', 'Seat', 'Current plan / assign', 'Reports', 'Action'],
          investigators.map(u => {
            const current = planFor(u);
            return [e(u.email), u.is_active ? 'Active' : 'Inactive', '<select class="field" data-user-plan="' + e(u.id) + '">' +
              d.plans.map(p => '<option value="' + e(p.plan) + '"' + (p.plan === current ? ' selected' : '') + '>' + e(p.plan.toUpperCase()) + '</option>').join('') +
              '</select>', reportRights('user', u.id, (d.user_reports || {})[u.id] || {}, true), '<button class="btn secondary" type="button" data-user-plan-save="' + e(u.id) + '">Assign plan</button>'];
          }));
    } catch (err) { $('ccPlans').innerHTML = '<div class="message error">' + e(err.message) + '</div>'; }
  }

  // One choice for each of the two reports. A person can follow the plan or have a right of their own.
  function reportRights(kind, holder, rights, follows) {
    return ['quick', 'advanced'].map(r => '<label class="hint" style="display:block">' + (r === 'quick' ? 'Quick ' : 'Advanced ') + '<select class="field" data-report-right="' + r + '" data-kind="' + kind + '" data-holder="' + e(holder) + '" aria-label="' + r + ' report">' +
      (follows ? [['', 'As the plan'], ['true', 'Yes'], ['false', 'No']] : [['true', 'Yes'], ['false', 'No']]).map(o => '<option value="' + o[0] + '"' + (String(rights[r] ?? '') === o[0] ? ' selected' : '') + '>' + o[1] + '</option>').join('') + '</select></label>').join('');
  }

  async function saveReportRight(ev) {
    const select = ev.target.closest('[data-report-right]');
    if (!select) return;
    const all = [...select.closest('tr').querySelectorAll('[data-report-right]')], value = v => v === '' ? null : v === 'true';
    all.forEach(s => { s.disabled = true; });
    try {
      await api('/api/v1/admin/entitlements/reports/' + select.dataset.kind + '/' + encodeURIComponent(select.dataset.holder), {method: 'PUT', body: JSON.stringify(Object.fromEntries(all.map(s => [s.dataset.reportRight, value(s.value)])))});
      notify('Report rights saved and audited.', 'success');
    } catch (err) { notify(err.message, 'error'); await loadPlans(); }
    finally { all.forEach(s => { s.disabled = false; }); }
  }

  async function savePlan(ev) {
    const button = ev.target.closest('[data-plan-save]');
    if (!button) return;
    const plan = button.dataset.planSave;
    const wallet = document.querySelector('[data-plan-wallet="' + CSS.escape(plan) + '"]');
    const tx = document.querySelector('[data-plan-tx="' + CSS.escape(plan) + '"]');
    const walletValue = Number(wallet.value), txValue = Number(tx.value);
    if (!Number.isInteger(walletValue) || !Number.isInteger(txValue) ||
        walletValue < 0 || txValue < 0 || walletValue > 10000000 || txValue > 10000000) {
      return notify('Enter whole-number limits between 0 and 10,000,000.', 'error');
    }
    button.disabled = true;
    try {
      await api('/api/v1/admin/entitlements/' + encodeURIComponent(plan), {
        method: 'PUT', body: JSON.stringify({wallet_searches: walletValue, transaction_searches: txValue})
      });
      notify(plan.toUpperCase() + ' monthly search limits saved and audited.', 'success');
      await loadPlans();
    } catch (err) { notify(err.message, 'error'); }
    finally { button.disabled = false; }
  }

  async function loadProviders() {
    try {
      const d = await api('/api/v1/admin/providers');
      $('pvNote').textContent = d.note;
      $('pvTable').innerHTML = table(['Setting', 'Used for', 'Current', 'Set new value', ''], d.items.map(p => [
        `<span class="mono">${e(p.key)}</span>`, e(p.description),
        p.is_set ? `<span class="tag live">set</span> ${e(p.hint || '')}<br><span class="hint">${e(p.source)}${p.updated_by ? ' · ' + e(p.updated_by) + ' ' + e(fmtTime(p.updated_at)) : ''}</span>` : '<span class="tag">not set</span>',
        `<input class="field" type="${p.kind === 'url' ? 'url' : p.kind === 'text' ? 'text' : 'password'}" data-pvval="${e(p.key)}" placeholder="${p.kind === 'url' ? 'https://…' : p.kind === 'text' ? 'Value' : 'Paste key'}" autocomplete="off" style="min-width:200px">`,
        `<div class="formrow"><button class="btn secondary" type="button" data-pvset="${e(p.key)}">Save</button>` +
          (p.source === 'dashboard' ? `<button class="btn secondary" type="button" data-pvdel="${e(p.key)}">Remove</button>` : '') + '</div>']));
    } catch (err) { $('pvTable').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function providerAction(ev) {
    const set = ev.target.closest('[data-pvset]'), del = ev.target.closest('[data-pvdel]');
    try {
      if (set) {
        const key = set.dataset.pvset, input = document.querySelector(`[data-pvval="${CSS.escape(key)}"]`);
        if (!input.value.trim()) return notify('Paste a value first', 'error');
        const r = await api('/api/v1/admin/providers/' + encodeURIComponent(key), {method: 'PUT', body: JSON.stringify({value: input.value.trim()})});
        input.value = ''; notify(`Saved ${key}. ${r.next}`, 'success'); loadProviders();
      } else if (del) {
        if (!confirm('Remove the dashboard value for ' + del.dataset.pvdel + '?')) return;
        const r = await api('/api/v1/admin/providers/' + encodeURIComponent(del.dataset.pvdel), {method: 'DELETE'});
        notify(`Removed. Now using: ${r.now_using}`, 'success'); loadProviders();
      }
    } catch (err) { notify(err.message, 'error'); }
  }

  async function saveUserPlan(ev) {
    const button = ev.target.closest('[data-user-plan-save]');
    if (!button) return;
    const userId = button.dataset.userPlanSave;
    const select = document.querySelector('[data-user-plan="' + CSS.escape(userId) + '"]');
    if (select.value === 'free' && Array.from(select.options).some(o => o.defaultSelected && o.value === 'pro')) {
      if (!confirm('Cancel Pro for this investigator? Switching to Free immediately disables exports and reports. Make sure the investigator has exported any needed case reports first. Existing cases are kept.')) return;
    }
    button.disabled = true;
    try {
      await api('/api/v1/admin/entitlements/users/' + encodeURIComponent(userId), {
        method: 'PUT', body: JSON.stringify({plan: select.value})
      });
      notify('Investigator plan assignment saved and audited.', 'success');
      await loadPlans();
    } catch (err) { notify(err.message, 'error'); }
    finally { button.disabled = false; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('pvTable').addEventListener('click', providerAction);
    $('ccPlans').addEventListener('click', savePlan);
    $('ccPlans').addEventListener('change', saveReportRight);
    $('ccPlans').addEventListener('click', saveUserPlan);
    $('ccPlansRefresh').addEventListener('click', loadPlans);
    $('ccRefresh').addEventListener('click', load);
    if ($('ccMonth')) $('ccMonth').addEventListener('change', loadStatement);
    const onPage = () => { if ((location.hash || '').slice(1) === 'control') { load(); if (signedInUser && signedInUser.role === 'super_admin') { loadProviders(); loadPlans(); loadWorkload(); loadThroughput(); loadStatement(); loadLead(); globalThis.loadCommandCentre?.(); globalThis.loadSeats?.(); globalThis.loadEvidenceRetention?.(); } } };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.controlCentreUx = {workloadHtml, throughputHtml, statementHtml, leadHtml};
})();
