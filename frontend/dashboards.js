// AMLPro primary dashboards (S12.21, design references docs/design/references 02, 05-10).
// One dashboard band at the top of each tool page, built only from existing APIs the page already uses:
//   Command Centre (#overview)  GET /api/v1/home, /api/v1/chains, /api/v1/admin/central-intel/overview (Super Admin only)
//   Monitor (#watchlist)        GET /api/v1/monitoring/alerts, /api/v1/monitoring/status, /api/v1/workspace/watchlist
//   Risk (#screen)              GET /api/v1/intel/screen/queue, /api/v1/intel/sanctions/status
//   Cases (#cases)              GET /api/v1/cases (kanban by status; a card opens the existing case view)
//   DeFi (#safe)                GET /api/v1/intel/safe/watches
//   OSINT (#osint)              GET /api/v1/osint/domain-watches
//   Assistant (#assistant)      GET /api/v1/home, /api/v1/case-ai/status; every task opens the real tool
// Nothing is estimated; empty data shows guidance. Existing panels below each band are unchanged.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const num = v => (v === null || v === undefined || v === '') ? '—' : Number(v).toLocaleString('en-IN');
  const SEV = [['critical', 'Critical', '#f06a6a'], ['high', 'High', '#f6a36a'], ['medium', 'Medium', '#e3b25b'], ['low', 'Low', '#4cc38a']];
  const ICON = {
    shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
    flow: '<circle cx="6" cy="6" r="3"/><circle cx="18" cy="18" r="3"/><path d="M6 9v3a6 6 0 0 0 6 6h3"/>',
    folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    db: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>',
    bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    eye: '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    tag: '<path d="M12.6 2.6A2 2 0 0 0 11.2 2H4a2 2 0 0 0-2 2v7.2a2 2 0 0 0 .6 1.4l8.7 8.7a2.4 2.4 0 0 0 3.4 0l6.6-6.6a2.4 2.4 0 0 0 0-3.4z"/><circle cx="7.5" cy="7.5" r=".5"/>',
    alert: '<path d="m21.7 18-8-14a2 2 0 0 0-3.5 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    globe: '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
    layers: '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    spark: '<path d="M9.94 15.5A2 2 0 0 0 8.5 14.06l-6.14-1.58a.5.5 0 0 1 0-.96L8.5 9.94A2 2 0 0 0 9.94 8.5l1.58-6.14a.5.5 0 0 1 .96 0L14.06 8.5A2 2 0 0 0 15.5 9.94l6.14 1.58a.5.5 0 0 1 0 .96L15.5 14.06a2 2 0 0 0-1.44 1.44l-1.58 6.14a.5.5 0 0 1-.96 0z"/>',
  };
  const icon = k => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${ICON[k] || ''}</svg>`;
  const kpi = (ic, label, value, note = '', opts = {}) => `<${opts.href ? `a href="${e(opts.href)}"` : 'div'} class="ds-kpi${opts.primary ? ' is-primary' : ''}">` +
    `<span class="ds-kpi-icon">${icon(ic)}</span><span><span class="ds-kpi-label">${e(label)}</span><span class="ds-kpi-value">${e(value)}</span>` +
    `${note ? `<span class="ds-kpi-note">${note}</span>` : ''}</span></${opts.href ? 'a' : 'div'}>`;
  function donut(segs, centre, sub) {
    const tot = segs.reduce((s, x) => s + x.v, 0);
    if (!tot) return '<div class="ds-empty">Nothing to chart yet.</div>';
    const R = 52, C = 2 * Math.PI * R; let acc = 0;
    const arcs = segs.filter(x => x.v).map(x => { const l = x.v / tot * C; const s = `<circle r="${R}" cx="70" cy="70" fill="none" stroke="${x.c}" stroke-width="18" stroke-dasharray="${l} ${C - l}" stroke-dashoffset="${-acc}" transform="rotate(-90 70 70)"><title>${e(x.l)}: ${x.v}</title></circle>`; acc += l; return s; }).join('');
    return `<div class="ds-donut"><svg width="140" height="140" role="img" aria-label="${e(sub)}: ${segs.map(x => `${x.l} ${x.v}`).join(', ')}">${arcs}<text x="70" y="${sub.length > 12 ? 77 : 70}" text-anchor="middle" class="xv-big">${e(centre)}</text>${sub.length > 12 ? '' : `<text x="70" y="88" text-anchor="middle" class="xv-ax">${e(sub)}</text>`}</svg>${sub.length > 12 ? `<span class="hint">${e(sub)}</span>` : ''}` +
      `<table class="xv-mini"><tbody>${segs.map(x => `<tr><td><i class="xv-dot" style="background:${x.c}"></i>${e(x.l)}</td><td>${num(x.v)}</td><td>${tot ? (x.v / tot * 100).toFixed(0) + '%' : ''}</td></tr>`).join('')}</tbody></table></div>`;
  }
  const bars = rows => rows.length ? `<div class="ds-bars">${rows.map(([l, v, max, c]) => `<div class="ds-bar"><span>${e(l)}</span><div class="ds-bar-track"><div class="ds-bar-fill" style="width:${max ? v / max * 100 : 0}%${c ? ';background:' + c : ''}"></div></div><span class="ds-bar-value">${num(v)}</span></div>`).join('')}</div>` : '<div class="ds-empty">Nothing to chart yet.</div>';
  const panel = (title, body, cls = '', head = '') => `<div class="card ${cls}"><div class="ds-panel-head"><h3>${title}</h3>${head}</div>${body}</div>`;
  const ago = iso => { if (!iso) return 'never'; const m = Math.round((Date.now() - Date.parse(iso)) / 60000); return isNaN(m) ? '—' : m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`; };
  // New alerts of the last 7 days against the 7 days before, from the same list. Nothing is said when the list does not reach back that far.
  function weekChange(items, more) {
    const age = a => (Date.now() - Date.parse(a.created_at)) / 864e5, oldest = Math.max(0, ...items.map(age).filter(Number.isFinite));
    if (more && oldest < 14) return '';
    const now = items.filter(a => age(a) >= 0 && age(a) < 7).length, before = items.filter(a => age(a) >= 7 && age(a) < 14).length;
    return `${num(now)} new in 7 days, ${now === before ? 'as many as' : `<span class="${now > before ? 'ds-delta-down' : 'ds-delta-up'}">${now > before ? '▲' : '▼'} ${num(Math.abs(now - before))}</span> ${now > before ? 'more' : 'fewer'} than`} in the 7 before`;
  }
  const isAdmin = () => typeof signedInUser !== 'undefined' && signedInUser && signedInUser.role === 'super_admin';
  const settle = p => p.then(v => v, () => null);
  // A failed request is unknown, never zero or "none yet". data-retry makes the next visit ask again.
  const lost = (what, unknown) => `<div class="ds-empty" data-retry>${what}, so ${unknown} unknown. Open this page again to retry.</div>`;

  function stackedDays(items, days) {
    const today = new Date(); const keys = [];
    for (let i = days - 1; i >= 0; i--) { const d = new Date(today); d.setUTCDate(d.getUTCDate() - i); keys.push(d.toISOString().slice(0, 10)); }
    const m = Object.fromEntries(keys.map(k => [k, {critical: 0, high: 0, medium: 0, low: 0}]));
    let omitted = 0;
    for (const a of items) {
      const when = typeof a.created_at === "string" ? Date.parse(a.created_at) : NaN;
      if (!Number.isFinite(when) || when > today.getTime()) { omitted++; continue; }
      const k = new Date(when).toISOString().slice(0, 10);
      if (!m[k]) continue;
      if (!Object.hasOwn(m[k], a.severity)) { omitted++; continue; }
      m[k][a.severity]++;
    }
    const total = k => Object.values(m[k]).reduce((s, v) => s + v, 0);
    const peak = Math.max(0, ...keys.map(total)), mx = Math.max(1, peak);
    const W = 560, H = 180, step = (W - 40) / keys.length, bw = Math.min(26, step - 6);
    const g = keys.map((k, i) => { let y = H - 24; return SEV.slice().reverse().map(([s, l, c]) => { const h = m[k][s] / mx * (H - 44); y -= h; return h ? `<rect x="${32 + i * step}" y="${y}" width="${bw}" height="${h}" fill="${c}"><title>${k} ${l}: ${m[k][s]}</title></rect>` : ''; }).join(''); }).join('');
    const rows = keys.slice().reverse().map(k => {
      const breakdown = SEV.filter(([s]) => m[k][s]).map(([s, label]) => label + ' ' + m[k][s]).join(', ');
      return `<tr><th scope="row"><time datetime="${k}">${k}</time></th><td>${total(k)}</td><td>${breakdown || 'None'}</td></tr>`;
    }).join('');
    const times = [keys[0], keys[Math.floor(days / 2)], keys[days - 1]];
    return `<div class="ds-day-axis"><span>UTC days</span><span>Daily peak ${peak}</span></div>` +
      `<svg viewBox="0 0 ${W} ${H}" class="xv-chart" role="img" aria-label="Alerts created per day by severity, last ${days} days. Daily peak ${peak}. Counts follow the chart."><line x1="28" x2="${W}" y1="${H - 24}" y2="${H - 24}" class="xv-base"></line>${g}</svg>` +
      `<div class="ds-day-axis">${times.map(k => `<time datetime="${k}">${k.slice(5)}</time>`).join('')}</div>` +
      `<div class="ds-legend">${SEV.map(([, l, c]) => `<span><i style="background:${c}"></i>${l}</span>`).join('')}</div>` +
      (omitted ? `<p class="hint">${omitted} alert(s) omitted due to missing or invalid dates or severity.</p>` : '') +
      `<details class="ds-day-counts"><summary>Daily counts by severity</summary><table aria-label="Retrieved alerts by UTC date"><thead><tr><th scope="col">UTC date</th><th scope="col">Total</th><th scope="col">Severity</th></tr></thead><tbody>${rows}</tbody></table></details>`;
  }

  const D = {};
  D.overview = async () => {
    const [home, chains, ci] = await Promise.all([settle(api('/api/v1/home')), settle(api('/api/v1/chains')), isAdmin() ? settle(api('/api/v1/admin/central-intel/overview')) : null]);
    const actions = [['shield', 'Screen wallet', '#screen'], ['flow', 'Start trace', '#flow'], ['folder', 'Open case', '#cases']].concat(isAdmin() ? [['db', 'Central intelligence', '#central']] : []);
    const qa = `<div class="dash-actions" role="group" aria-label="Quick actions">${actions.map(([i, l, h]) => `<a class="dash-action" href="${h}">${icon(i)}<span>${e(l)}</span><span aria-hidden="true">→</span></a>`).join('')}</div>`;
    const sev = home?.open_alerts_by_severity;
    const cs = home?.cases_by_status;
    const alertCount = sev && Object.values(sev).reduce((a, b) => a + b, 0);
    const networks = Array.isArray(chains?.networks) ? chains.networks : null;
    let tiles;
    if (ci && ci.snapshot) {
      const s = ci.snapshot, L = s.unique_addresses_by_layer || {};
      tiles = kpi('db', 'Consolidated unique addresses', num(s.consolidated_unique_addresses), `Recount ${e(ago(s.computed_at))}`, {primary: true, href: '#central'}) +
        kpi('layers', 'MBAL valid addresses', num(L.unverified), 'Unverified intelligence') + kpi('db', 'BitcoinHeist observations', num(L.research), 'Research only') +
        kpi('tag', 'Attributed label addresses', num(L.labels), 'Source counts may overlap');
    } else {
      const live = networks ? networks.filter(n => n.runtime_status === 'LIVE').length : null;
      tiles = kpi('bell', 'Open alerts', num(alertCount), '', {primary: true, href: '#watchlist'}) +
        kpi('folder', 'Open cases', num(cs && Object.entries(cs).filter(([k]) => k !== 'closed').reduce((a, [, v]) => a + v, 0)), '', {href: '#cases'}) +
        kpi('check', 'Your open tasks', num(home && home.my_open_tasks), home && home.my_overdue_tasks ? `${num(home.my_overdue_tasks)} overdue` : '') +
        kpi('globe', 'Live networks', live === null ? '—' : num(live), networks ? `of ${num(chains.count)} supported` : '', {href: '#networks'});
    }
    const risk = !sev ? lost('Alert counts unavailable', 'open alerts are') : donut(SEV.map(([k, l, c]) => ({l, v: sev[k] || 0, c})), num(alertCount), 'open alerts');
    const rc = home?.recent_cases;
    const recent = !Array.isArray(rc) ? lost('Recent investigations unavailable', 'your recent cases are') : rc.length ? `<div class="tablewrap"><table><thead><tr><th>Case</th><th>Title</th><th>Priority</th><th>Status</th><th>Updated</th></tr></thead><tbody>${rc.map(c =>
      `<tr><td><button type="button" class="link dash-case" data-dash-case="${e(c.id)}">${e(String(c.id).slice(-8))}</button></td><td>${e(c.title)}</td><td><span class="${badgeClass(cap(c.priority))}">${e(cap(c.priority))}</span></td><td>${e(String(c.status).replace(/_/g, ' '))}</td><td>${e(fmtTime(c.updated_at))}</td></tr>`).join('')}</tbody></table></div>`
      : '<div class="ds-empty">No cases yet. <a class="link" href="#cases">Open a case</a>.</div>';
    const nets = networks ? networks.slice().sort((a, b) => (b.runtime_status === 'LIVE') - (a.runtime_status === 'LIVE')).slice(0, 12) : [];
    const cov = nets.length ? `<div class="dash-nets">${nets.map(n => `<div class="dash-net"><span>${e(n.name)}${n.symbol ? ` <small class="hint">${e(n.symbol)}</small>` : ''}</span>${n.runtime_status === 'LIVE' ? '<span class="badge b-ok">Live</span>' : `<span class="badge">${e(String(n.runtime_status || 'Not verified').toLowerCase().replace(/_/g, ' '))}</span>`}</div>`).join('')}</div><p class="hint"><a class="link" href="#networks">All ${num(chains.count)} networks</a> · Live = verified against the public source.</p>` : lost('Network list unavailable', 'network coverage is');
    return `<div class="dash-title"><h2>Investigation Command Centre</h2></div>${qa}<div class="ds-kpis">${tiles}</div>` +
      `<div class="dash-grid2">${panel('Fund flow of your latest saved graph', `<div id="ovFlow">${globalThis.platformViz ? await globalThis.platformViz.latest() : ''}</div>`)}${panel('Open alerts by severity', risk)}</div>` +
      `<div class="dash-grid2 mt">${panel('Recent investigations', recent, '', '<a class="link" href="#cases">View all</a>')}${panel('Supported network coverage', cov)}</div>`;
  };
  const cap = s => String(s || '').replace(/^./, c => c.toUpperCase());

  D.watchlist = async () => {
    const [al, st, wl] = await Promise.all([settle(api('/api/v1/monitoring/alerts?limit=500')), settle(api('/api/v1/monitoring/status')), settle(api('/api/v1/workspace/watchlist'))]);
    const items = (al && al.items) || [], counts = (al && al.counts) || {};
    const live = items.filter(a => a.status !== 'resolved');
    globalThis.pageTabs?.count('watchlist', 'alerts', al ? counts.open || 0 : 0);
    const tiles = kpi('eye', 'Monitored wallets', num(wl ? (wl.items || []).length : null), '', {primary: true}) +
      kpi('bell', 'Open alerts', num(al ? counts.open || 0 : null), al ? weekChange(items, al.has_more) : '') + kpi('check', 'Acknowledged (in review)', num(al ? counts.acknowledged || 0 : null)) +
      kpi('clock', 'Last monitoring run', st ? ago(st.last_run_at) : '—', st ? `${st.background_job ? `every ${num(st.interval_minutes)} min` : 'background job off'} · ${e(st.real_time ? 'real time' : 'polling')}` : '');
    const urgent = live.filter(a => a.severity === 'critical' || a.severity === 'high').slice(0, 5);
    const queue = urgent.length ? `<div class="dash-queue">${urgent.map(a => `<button type="button" class="dash-q" data-dash-alert="${e(a.id)}"><span class="${badgeClass(cap(a.severity))}">${e(cap(a.severity))}</span><span><b>${e(a.title || 'Alert')}</b><br><span class="hint mono">${e(a.network)} · ${e(short(a.address))}</span></span><span class="hint">${e(ago(a.created_at))}</span></button>`).join('')}</div>`
      : '<div class="ds-empty">No open critical or high alerts.</div>';
    const gone = al ? '' : lost('Alerts could not be loaded', 'alert activity is');
    return `<div class="ds-kpis">${tiles}</div><div class="dash-grid3">${panel('Alert activity (last 14 days)', gone || stackedDays(items, 14))}` +
      panel('Open alert severity', gone || donut(SEV.map(([k, l, c]) => ({l, v: live.filter(a => a.severity === k).length, c})), num(live.length), 'open + in review')) +
      panel('Urgent review queue', gone || queue, '', '<button type="button" class="link" data-dash-scroll="monStatus">All alerts</button>') + '</div>' +
      (al && al.has_more ? '<p class="hint">Charts use the latest 500 alerts.</p>' : '');
  };

  D.screen = async () => {
    const [q, s] = await Promise.all([settle(api('/api/v1/intel/screen/queue?state=open&limit=1&offset=0')), settle(api('/api/v1/intel/sanctions/status'))]);
    const c = (q && q.counts) || {};
    globalThis.pageTabs?.count('screen', 'queue', (+c.needs_review || 0) + (+c.escalated || 0));
    const segs = [{l: 'Need review', v: +c.needs_review || 0, c: '#f6a36a'}, {l: 'Escalated', v: +c.escalated || 0, c: '#f06a6a'}, {l: 'Reviewed', v: +c.reviewed || 0, c: '#4cc38a'}, {l: 'No finding', v: +c.no_finding || 0, c: '#6b6f78'}];
    const tiles = kpi('alert', 'Need review', num(c.needs_review), '<button type="button" class="link" data-dash-scroll="sqCard">Open the queue</button>', {primary: true}) + kpi('shield', 'Escalated', num(c.escalated)) +
      kpi('check', 'Reviewed', num(c.reviewed)) + kpi('db', 'Sanctioned addresses screened against', !s ? '—' : s.last_successful_update ? num(s.active_addresses) : 'Not loaded', !s ? 'List status could not be checked' : s.last_successful_update ? `List synced ${e(ago(s.last_successful_update.retrieved_at))}` : '');
    return `<div class="ds-kpis">${tiles}</div><div class="xv-grid two-col">${panel('Screening outcomes', q ? donut(segs, num(segs.reduce((a, x) => a + x.v, 0)), 'screened') : lost('The review queue could not be loaded', 'items waiting for review are'))}` +
      panel('How risk is decided', '<div class="ds-timeline"><div><b>Exact match</b><br><span class="hint">Address checked against the official sanctions lists and your watchlists.</span></div><div><b>Exposure</b><br><span class="hint">Direct and indirect counterparties with sanctioned or high-risk labels.</span></div><div><b>Model factors</b><br><span class="hint">Behaviour, attribution and data coverage, each shown with its weight on the wallet page.</span></div><div class="pending"><b>Analyst decision</b><br><span class="hint">A person reviews every finding; scores are leads, never proof.</span></div></div>') + '</div>';
  };

  const CASE_COLS = [['open', 'Open'], ['in_progress', 'In progress'], ['pending_review', 'Pending review'], ['closed', 'Closed']];
  // The filter works on the cases that are loaded; the search below asks the server.
  const caseFilter = {text: '', priority: '', mine: false}; let caseList = [];
  function caseMatches(r, f, me) {
    const words = f.text.toLowerCase().split(/\s+/).filter(Boolean), all = [r.id, r.title, r.subject_address, r.network, r.assigned_to].join(' ').toLowerCase();
    return words.every(w => all.includes(w)) && (!f.priority || r.priority === f.priority) && (!f.mine || !!me && String(r.assigned_to || '').toLowerCase() === me.toLowerCase());
  }
  function boardHtml(rows, total) {
    const by = k => rows.filter(r => r.status === k);
    return (rows.length < total ? `<p class="hint" role="status">${num(rows.length)} of ${num(total)} loaded cases fit the filter.</p>` : '') + `<div class="dash-kanban">${CASE_COLS.map(([k, l]) => `<div class="dash-col"><div class="dash-col-head"><b>${e(l)}</b><span class="badge">${by(k).length}</span></div>${by(k).slice(0, 12).map(r =>
      `<button type="button" class="dash-card" data-dash-case="${e(r.id)}"><span class="dash-card-top"><b class="mono">${e(String(r.id).slice(-8))}</b><span class="${badgeClass(cap(r.priority))}">${e(cap(r.priority))}</span></span><span>${e(r.title)}</span>` +
      `<span class="hint">${r.assigned_to ? e(r.assigned_to) + ' · ' : ''}updated ${e(ago(r.updated_at))}</span>${r.subject_address ? `<span class="hint mono">${e(r.network)} · ${e(short(r.subject_address))}</span>` : ''}</button>`).join('') || '<p class="hint">None</p>'}${by(k).length > 12 ? `<p class="hint">+${by(k).length - 12} more in the table below</p>` : ''}</div>`).join('')}</div>`;
  }
  const meNow = () => (typeof signedInUser !== 'undefined' && signedInUser && signedInUser.email) || '';
  D.cases = async () => {
    const d = await settle(api('/api/v1/cases?limit=100')); const rows = caseList = (d && d.items) || [];
    const by = k => rows.filter(r => r.status === k);
    const tiles = CASE_COLS.map(([k, l], i) => kpi(['folder', 'flow', 'eye', 'check'][i], l, num(d ? by(k).length : null), '', {primary: i === 0})).join('');
    const board = !d ? lost('Cases could not be loaded', 'your case counts are') : rows.length ? `<div id="caseBoardOut">${boardHtml(rows.filter(r => caseMatches(r, caseFilter, meNow())), rows.length)}</div>`
      : '<div class="ds-empty">No cases yet. Create one with the form below.</div>';
    const bar = `<div class="formrow" id="caseBoardBar" role="search" aria-label="Filter the case board" style="margin-bottom:12px"><input class="field" id="cbText" value="${e(caseFilter.text)}" placeholder="Filter by title, reference or address" aria-label="Filter by title, reference or address" style="flex:1;min-width:200px">` +
      `<select class="field" id="cbPriority" aria-label="Priority"><option value="">Any priority</option>${['critical', 'high', 'medium', 'low'].map(p => `<option value="${p}"${p === caseFilter.priority ? ' selected' : ''}>${cap(p)}</option>`).join('')}</select>` +
      `<label class="hint"><input type="checkbox" id="cbMine"${caseFilter.mine ? ' checked' : ''}> Assigned to me</label><button class="btn" type="button" data-dash-new>New case</button></div>`;
    return `<div class="ds-kpis">${tiles}</div>${panel('Case board', `<div class="dash-case-area">${(d && rows.length ? bar : '') + board}</div>`, '', '<span class="hint">Select a case to open it</span>')}`;
  };
  document.addEventListener('input', ev => {
    if (!ev.target.closest?.('#caseBoardBar')) return;
    const at = id => document.getElementById(id);
    Object.assign(caseFilter, {text: at('cbText').value, priority: at('cbPriority').value, mine: at('cbMine').checked});
    at('caseBoardOut').innerHTML = boardHtml(caseList.filter(r => caseMatches(r, caseFilter, meNow())), caseList.length);
  });

  D.safe = async () => {
    const d = await settle(api('/api/v1/intel/safe/watches')); const w = (d && d.items) || [];
    const nets = {}; for (const x of w) nets[x.network] = (nets[x.network] || 0) + 1;
    const recent = w.filter(x => x.last_checked_at && Date.now() - Date.parse(x.last_checked_at) < 864e5).length;
    const n = v => num(d ? v : null);
    const tiles = kpi('shield', 'Monitored Safes', n(w.length), '', {primary: true}) + kpi('globe', 'Networks', n(Object.keys(nets).length)) +
      kpi('clock', 'Checked in the last 24 h', n(recent)) + kpi('alert', 'Last check failed', n(w.filter(x => x.last_error).length));
    const mx = Math.max(0, ...Object.values(nets));
    return `<div class="ds-kpis">${tiles}</div><div class="xv-grid two-col">${panel('Safes by network', d ? bars(Object.entries(nets).sort((a, b) => b[1] - a[1]).map(([k, v]) => [netName(k), v, mx])) : lost('Monitored Safes could not be loaded', 'their state is'))}` +
      panel('DeFi review workflow', '<div class="ds-timeline"><div><b>Monitor</b><br><span class="hint">Add a Safe; new proposals, signatures and executions raise alerts.</span></div><div><b>Decode before signing</b><br><span class="hint">Paste a proposal into "Review a proposal before signing" to see what it would do.</span></div><div><b>Decode a transaction</b><br><span class="hint">Swaps, pools and mixers are decoded on each transaction (Explorer → Transaction).</span></div></div>') + '</div>';
  };

  D.osint = async () => {
    const d = await settle(api('/api/v1/osint/domain-watches')); const w = (d && d.items) || [];
    const hrs = (d && d.check_hours) || 24;
    const fresh = w.filter(x => x.last_checked_at && Date.now() - Date.parse(x.last_checked_at) < hrs * 36e5 * 1.5).length;
    const n = v => num(d ? v : null);
    const tiles = kpi('globe', 'Watched domains', n(w.length), '', {primary: true}) + kpi('clock', `Checked within ${hrs} h`, n(fresh)) +
      kpi('eye', 'Not checked yet', n(w.filter(x => !x.last_checked_at).length)) + kpi('flow', 'Scam network analysis', 'Open', 'Victim wallets to shared counterparties', {href: '#scam'});
    // The recorded changes of the domains checked last; a timeline that could not be read is said, because a silent one looks like "no change".
    const asked = w.filter(x => x.last_checked_at).sort((a, b) => b.last_checked_at.localeCompare(a.last_checked_at)).slice(0, 6);
    const lines = await Promise.all(asked.map(x => settle(api(`/api/v1/osint/domain-watches/${encodeURIComponent(x.id)}/timeline`)).then(t => t && Array.isArray(t.events) ? t : null))), failed = lines.filter(x => !x).length;
    const say = v => { const t = v === null || v === undefined ? 'nothing' : typeof v === 'string' ? v : Array.isArray(v) ? v.join(', ') : Object.entries(v).map(([k, x]) => `${k} ${[x].flat().join(', ') || 'none'}`).join('; '); return t.length > 110 ? t.slice(0, 108) + '…' : t; };
    const field = f => f === 'dns' ? 'DNS' : f.replace(/_/g, ' ');
    const events = lines.flatMap(t => t ? t.events.map(ev => ({...ev, domain: t.domain})) : []).concat(w.filter(x => !x.last_checked_at).map(x => ({at: x.created_at, kind: 'waiting', domain: x.domain, changes: []}))).sort((a, b) => String(b.at).localeCompare(String(a.at)));
    const tl = !d ? lost('Watched domains could not be loaded', 'changes to them are') : !w.length ? '<div class="ds-empty">No watched domains yet. Look up a domain and choose Watch.</div>' :
      (failed ? `<p class="message error">The changes of ${num(failed)} domain(s) could not be loaded, so nothing is said about them here.</p>` : '') +
      `<div class="ds-timeline">${events.slice(0, 10).map(x => `<div class="${x.kind === 'waiting' ? 'pending' : ''}"><time>${e(fmtTime(x.at))}</time><br><b>${e(x.domain)}</b> <span class="hint">${x.kind === 'waiting' ? 'added, first check pending' : x.kind === 'baseline' ? `first record: ${e(x.changes.map(c => field(c.field)).join(', '))}` : x.changes.slice(0, 4).map(c => `${e(field(c.field))}: ${e(say(c.before))} → ${e(say(c.after))}`).join('<br>')}</span></div>`).join('')}</div>` +
      (w.length > asked.length + w.filter(x => !x.last_checked_at).length ? '<p class="hint">Shows the domains checked last; the list below has a timeline for each.</p>' : '');
    return `<div class="ds-kpis">${tiles}</div>${panel('Domain watch activity', tl)}`;
  };

  D.assistant = async () => {
    const [home, st] = await Promise.all([settle(api('/api/v1/home')), settle(api('/api/v1/case-ai/status'))]);
    // The last word is the step of the hand-over (handoff.js) that takes the wallet of the chosen case along.
    const tasks = [['shield', 'Summarise a wallet\'s risk', 'Risk factors, sanctions, exposure and a summary with its evidence.', '#wallet', 'Explorer'],
      ['flow', 'Trace fund flow and key hops', 'Fund flow canvas with Sankey, timeline and evidence views.', '#flow', 'flow'],
      ['layers', 'Find related addresses', 'Auto trace and clustering for the wallet you are investigating.', '#graph', 'Trace'],
      ['alert', 'Assess exposure to high-risk services', 'Screening with direct and indirect exposure.', '#screen', 'Risk'],
      ['folder', 'Draft a case summary or report', 'A person approves before anything is final.', '#cases', 'case']];
    const rc = (home && home.recent_cases) || [];
    const ai = st ? (st.enabled ? 'AI case summaries are on: each case can draft a summary from its evidence, with citations.' : 'AI case summaries are off; the assistant gives rule-based, evidence-cited summaries on wallet and case pages.') : 'Assistant status unavailable.';
    const desk = globalThis.assistantDesk, chosen = desk ? desk.chosen() : '';
    return `<div class="dash-title"><h2>Investigation Assistant</h2><p class="hint">Evidence-grounded help that cites what it used. Every suggestion is a lead for an analyst, not a conclusion.</p></div>
      <div class="dash-grid3 assistant"><div class="ds-col">${panel('Recent investigations', rc.length ? `<div class="dash-queue">${rc.map(c => `<button type="button" class="dash-card" data-as-case="${e(c.id)}" aria-pressed="${c.id === chosen}"><b>${e(c.title)}</b><span class="hint">${e(String(c.status).replace(/_/g, ' '))} · updated ${e(ago(c.updated_at))}</span></button>`).join('')}</div>` : home && Array.isArray(home.recent_cases) ? '<div class="ds-empty">No cases yet.</div>' : lost('Recent investigations unavailable', 'your recent cases are'), '', '<a class="link" href="#cases">View all</a>')}
      ${panel('Common tasks', `<div class="dash-tasks">${tasks.map(([i, l, d, h, step]) => `<a class="dash-task" href="${h}" data-as-step="${step}">${icon(i)}<span><b>${e(l)}</b><span class="hint">${e(d)}</span></span><span aria-hidden="true">›</span></a>`).join('')}</div>`)}</div>
      <section class="card" id="asDesk" aria-live="polite" aria-label="The chosen investigation">${desk ? desk.desk() : ''}</section>
      <div class="ds-col">${panel('Cited evidence', `<div id="asCited">${desk ? desk.cited() : ''}</div>`)}
      ${panel('Coverage and caveats', `<div id="asCoverage">${desk ? desk.coverage() : ''}</div><p>${e(ai)}</p><ul class="hint"><li>Answers rest on retrieved on-chain records and the labels shown with their source and confidence.</li><li>Labels are third-party or research data and can be wrong; ownership and intent are never confirmed by the assistant.</li><li>Human approval is required before a report is finalised or shared.</li></ul>`)}</div></div>`;
  };

  const last = {}, FORM_FIRST = ['overview', 'screen', 'safe', 'osint'];
  // Where the height of the figures does not depend on the data, the place has the same parts: the case board has a fixed height and its
  // columns scroll, so the case form below stands where it will stay, however many cases arrive (hosted CI measured a jump of 0.21 before).
  const WAIT = {cases: panel('Case board', '<div class="dash-case-area"><div class="ds-empty">Loading dashboard…</div></div>', '', '<span class="hint">Select a case to open it</span>')};
  // The place of the figures stands from the start, about as high as they will be.
  function place(page) {
    const sec = document.querySelector(`.page[data-page="${page}"]`), there = sec && sec.querySelector(':scope > .dash');
    if (!sec || there) return there;
    // Where the page starts with a form, the form stays first: people come to check an address, not to read figures.
    const form = FORM_FIRST.includes(page) ? sec.querySelector(':scope > [data-form-result]') || sec.querySelector(':scope > .card') : null;
    (form || sec).insertAdjacentHTML(form ? 'afterend' : 'afterbegin', `<div class="dash dash-wait${form ? ' mt' : ''}" id="dash-${page}" aria-live="polite" aria-busy="true"><div class="ds-kpis" aria-hidden="true">${'<div></div>'.repeat(4)}</div>${WAIT[page] || '<div class="card"><div class="ds-empty">Loading dashboard…</div></div>'}</div>`);
    return sec.querySelector(':scope > .dash');
  }
  async function render(page) {
    if (!D[page] || !document.querySelector(`.page[data-page="${page}"].active`) || document.getElementById('appShell')?.classList.contains('hidden')) return;
    if (last[page] && Date.now() - last[page] < 30000) return; last[page] = Date.now();
    const box = place(page);
    try { box.innerHTML = await D[page](); if (box.innerHTML.includes('data-retry')) delete last[page]; } catch (err) { delete last[page]; box.innerHTML = `<div class="ds-empty">Dashboard unavailable: ${e(err.message)}</div>`; }
    box.classList.remove('dash-wait'); box.removeAttribute('aria-busy');
  }
  function current() { const p = (location.hash || '#overview').slice(1); return D[p] ? p : null; }
  document.addEventListener('click', ev => {
    const sc = ev.target.closest('[data-dash-scroll]');
    if (sc) { const t = document.getElementById(sc.dataset.dashScroll); if (t) t.closest('.card, section').scrollIntoView({behavior: globalThis.amlproScrollBehavior?.() || 'auto', block: 'start'}); return; }
    if (ev.target.closest('[data-dash-new]')) { const t = document.getElementById('caseTitle'); t.scrollIntoView({block: 'center'}); t.focus({preventScroll: true}); return; }
    const alert = ev.target.closest('[data-dash-alert]');
    if (alert) { globalThis.openAlert?.(alert.dataset.dashAlert); return; }
    const c = ev.target.closest('[data-dash-case]');
    if (c && typeof openCase === 'function') { ev.preventDefault(); location.hash = '#cases'; setTimeout(() => openCase(c.dataset.dashCase), 50); }
  });
  document.addEventListener('DOMContentLoaded', () => {
    for (const s of document.querySelectorAll('.page')) new MutationObserver(() => { if (s.classList.contains('active')) render(s.dataset.page); }).observe(s, {attributes: true, attributeFilter: ['class']});
    Object.keys(D).forEach(place);
    const shell = document.getElementById('appShell'), first = () => {
      const p = current();
      if (shell?.classList.contains('hidden')) for (const page of Object.keys(last)) { delete last[page]; document.getElementById('dash-' + page)?.remove(); place(page); }   // signed out: the next person never sees these figures
      else if (p) render(p);
    };
    if (shell) new MutationObserver(first).observe(shell, {attributes: true, attributeFilter: ['class']});   // as soon as somebody is signed in
    first();
  });
  if (typeof window !== 'undefined') window.__dashboards = {D, render, kpi, donut, bars, stackedDays, caseMatches, boardHtml};
})();
