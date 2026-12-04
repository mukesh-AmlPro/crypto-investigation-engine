// AMLPro: Super Admin control centre (read-only overview; changes happen on the linked pages).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const label = k => k.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
  const stat = (name, value, note, warn) => `<div class="card"><div class="statlabel">${e(name)}</div><div class="statvalue" style="${warn ? 'color:var(--amber)' : ''}">${e(value)}</div><div class="statnote">${e(note || '')}</div></div>`;
  const kv = obj => table(['Item', 'Value'], Object.entries(obj).map(([k, v]) => [e(label(k)), e(v === null || v === undefined ? '—' : v)]));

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
      $('ccUsage').innerHTML = kv(d.usage_last_30_days) + '<p class="hint">Most active users</p>' +
        table(['User', 'Investigation requests'], d.top_users_last_30_days.map(u => [e(u.email), e(u.requests)]));
      const sec = d.security_last_7_days;
      $('ccSecurity').innerHTML = table(['Event', 'Outcome', 'Count'], sec.counts.map(c => [e(c.action), e(c.outcome), e(c.n)])) +
        '<p class="hint">Latest</p>' + table(['Time', 'Event', 'Who / target', 'IP'], sec.recent.slice(0, 10).map(r => [e(fmtTime(r.created_at)), e(r.action + ' · ' + r.outcome),
          e(r.actor_email || r.target_id || '—'), e(r.ip || '—')]));
      const n = d.networks, s = d.sanctions;
      $('ccData').innerHTML = kv({networks: n.total, ...Object.fromEntries(Object.entries(n.by_status).map(([k, v]) => ['status ' + k, v])),
        last_network_check: n.last_checked_at ? fmtTime(n.last_checked_at) : 'never',
        sanctions_addresses: s.active_addresses, sanctions_last_update: s.last_successful_update ? fmtTime(s.last_successful_update) : 'never',
        sanctions_data_stale: s.stale ? 'yes — update from OFAC' : 'no', audit_entries: d.audit.entries,
        last_audit_checkpoint: d.audit.last_checkpoint_at ? fmtTime(d.audit.last_checkpoint_at) : 'none'}) +
        '<p class="hint"><a class="link" href="#sanctions">Sanctions data →</a></p>';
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

  document.addEventListener('DOMContentLoaded', () => {
    $('ccRefresh').addEventListener('click', load);
    const onPage = () => { if ((location.hash || '').slice(1) === 'control') load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
})();
