// AMLPro Central Intelligence Database (Super Admin workspace). Every figure is read from the production database.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const n = v => v === null || v === undefined ? '—' : Number(v).toLocaleString('en-IN');
  const mb = v => v === null || v === undefined ? '—' : Math.round(v / 1048576).toLocaleString('en-IN') + ' MB';
  const B = '/api/v1/admin/central-intel';
  const tbl = (h, rows) => rows.length ? '<div class="tablewrap"><table><thead><tr>' + h.map(x => `<th>${e(x)}</th>`).join('') + '</tr></thead><tbody>' +
    rows.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</tbody></table></div>' : '<p class="hint">Nothing to show.</p>';
  const bars = (obj, top) => { const ent = Object.entries(obj || {}).sort((a, b) => b[1] - a[1]); const max = top || Math.max(1, ...ent.map(x => x[1]));
    return ent.map(([k, v]) => `<div class="ci-bar"><span>${e(k)}</span><i style="width:${Math.max(0.5, 100 * v / max)}%"></i><em>${n(v)}</em></div>`).join('') || '<p class="hint">No data yet.</p>'; };
  const topBars = (obj, k) => { const all = Object.entries(obj || {}).sort((a, b) => b[1] - a[1]); return bars(Object.fromEntries(all.slice(0, k))) + (all.length > k ? `<details class="mt"><summary>${all.length - k} more networks</summary>${bars(Object.fromEntries(all.slice(k)), all[0][1])}</details>` : ''); };
  const pill = s => `<span class="ci-pill ${s === 'ok' || s === true ? 'ok' : 'warn'}">${e(s === true ? 'yes' : s === false ? 'no' : s)}</span>`;
  // Licence policy, bundled lists and reviewed off-chain sources (S13.7).
  function licenceHtml(d) {
    const safe = (url, text) => /^https:\/\//.test(url || '') ? `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(text)}</a>` : e(text);
    const reg = d.register || {sources: [], states: {}};
    const old = (d.freshness || []).filter(x => x.out_of_date).length;
    return `<div class="ci-card mt"><h3>How fresh the data is</h3><p class="hint">${old ? n(old) + ' source(s) need attention.' : 'All sources are within their limits.'} Official lists should refresh within 2 days; shipped lists are rebuilt within 180 days.</p>` +
      tbl(['Source', 'Kind', 'Last updated', 'Age in days', 'Status'], (d.freshness || []).map(x => [e(x.dataset), e(x.kind), e(String(x.updated || 'never').slice(0, 10)), n(x.age_days), pill(x.out_of_date ? 'out of date' : 'ok') + (x.last_attempt_failed ? ' ' + pill('last attempt failed') : '')])) + '</div>' +
      '<div class="ci-card mt"><h3>Licence policy</h3>' + tbl(['Class', 'Meaning', 'Rule'], (d.licence_policy || []).map(c => [e(c.class), e(c.name), e(c.rule)])) + '</div>' +
      '<div class="ci-card mt"><h3>Lists shipped with AMLPro</h3>' + tbl(['List', 'Class', 'Licence', 'Records', 'Unique', 'Checked', 'Changes made'], (d.bundled || []).map(b => [safe(b.url, b.dataset), e(b.class), e(b.licence), n(b.records), n(b.unique), e(b.version), e(b.changes)])) + '</div>' +
      `<div class="ci-card mt"><h3>Off-chain source register</h3><p class="hint">Reviewed ${e(reg.reviewed)}. ${e(reg.note)}</p>` + tbl(['Source', 'Gives', 'Class', 'Status', 'Terms'], reg.sources.map(x => [safe(x.url, x.name), e(x.gives), e(x.class), e(reg.states[x.state] || x.state), e(x.terms)])) + '</div>';
  }
  // The owner's tiers: every address is classified or unknown, all other rows are parts. Measured storage and the edition of the contract index stand below.
  const gb = v => v === null || v === undefined ? '—' : (v / 1e9).toLocaleString('en-IN', {maximumFractionDigits: 2}) + ' GB';
  function tiersHtml(d) {
    const t = d.tiers, s = d.storage || {}, x = d.index || {indexes: [], files: []};
    const names = {heuristic_only: 'Known only by inference (heuristic)', conflicting: 'Labels contradict each other', research_only: 'Only in research data', quarantined_records: 'Quarantined records (refused rows)',
      expired_or_withdrawn_labels: 'Expired or withdrawn labels', official_sanctions_matches: 'Official sanctions addresses'};
    const states = {ready: 'ready', checking: 'being checked', loading: 'being loaded', failed: 'not loaded', refused: 'refused'};
    const files = (x.files || []).filter(f => f.status !== 'ready').map(f => `<p class="hint">Index for ${e(f.network)}: ${e(states[f.status] || f.status)}${f.status === 'loading' ? ` (${Math.floor(100 * f.done_bytes / f.total_bytes)}%)` : ''}${f.reason ? '. ' + e(f.reason) : ''}</p>`).join('');
    const tiers = !t ? `<p class="hint">${d.recount_needed ? 'The last count is older than this table. Choose Recount now.' : 'The first count has not finished yet.'}</p>` :
      `<p><b>${e(t.target.reached_percent)}%</b> of the target of ${n(t.target.classified)} classified addresses. ${e(t.target.usable_percent)}% counts only data that may be used commercially.</p>` +
      (t.code_index && t.code_index.without_use ? `<p class="hint">${n(t.code_index.without_use)} of the contracts are gas storage stubs or hold no code. They are counted, but they say little in an investigation.</p>` : '') +
      tbl(['Tier', 'Addresses', 'Part of', 'Meaning'], t.tiers.map(r => [`<b>${e(r.name)}</b>`, n(r.addresses), e((t.tiers.find(p => p.id === r.part_of) || {name: '—'}).name), e(r.meaning)])) +
      `<p class="hint">${e(t.note)}</p>` + tbl(['Counted beside the tiers', 'Number'], Object.entries(t.beside).map(([k, v]) => [e(names[k] || k), n(v)]));
    const kinds = x.indexes.map(i => `<h4>Contract types on ${e(i.network)}: ${n(i.addresses)} addresses</h4>` + tbl(['Type', 'Addresses', 'What the code shows'], i.kinds.map(k => [e(k.kind.replace(/-/g, ' ')), n(k.addresses), e(k.meaning)])) +
      `<p class="hint">${e(i.source.name)}, ${e(i.source.licence)}, as of ${e(i.as_of)}. ${n(i.programs)} different programs. ${e(i.bytes_per_address)} bytes per address, ${gb(i.file_bytes)} in all, kept beside the database.</p>`).join('');
    const room = s.available ? `<p class="hint">Measured: ${e(s.bytes_per_address)} bytes for one address in the database, with one backup copy. ${gb(s.volume.usable)} of ${gb(s.volume.total)} can still be used.</p>` +
      tbl(['Addresses in the database', 'More space needed', 'Fits'], s.goals.map(g => [n(g.addresses), gb(g.more_bytes), pill(g.fits ? 'ok' : 'short by ' + gb(g.short_by))])) + `<p class="hint">${e(s.note)}</p>` + (x.indexes.length ? `<p class="hint">In the compact index the target of ${n((t || {target: {classified: 250000000}}).target.classified)} addresses needs about ${gb((t || {target: {classified: 250000000}}).target.classified * x.indexes[0].bytes_per_address)}, with a contract type and nothing else for each.</p>` : '') : `<p class="hint">${e(s.reason || 'The storage was not measured.')}</p>`;
    return '<div class="ci-card mt" id="ciTiers"><h3>What is known about the addresses</h3>' + tiers + '</div>' +
      `<div class="ci-card mt"><h3>Index of contract types</h3>${files}${kinds || '<p class="hint">No index is loaded.</p>'}<p class="hint">${e(x.not_found_means || '')} ${e(x.limits || '')}</p></div>` +
      `<div class="ci-card mt"><h3>Room for more addresses</h3>${room}</div>`;
  }
  let current = 'overview', again = null;

  // The file of contract types comes in after each start of the server, and the totals hold it only after the next count: say which of the two is still open.
  const loadingFile = x => ((x && x.files) || []).find(f => f.status === 'checking' || f.status === 'loading');
  const percent = f => Math.floor(100 * (f.done_bytes || 0) / (f.total_bytes || 1));
  function indexNote(o) {
    const x = o.index; if (!x || x.enabled === false) return '';
    const open = loadingFile(x), bad = (x.files || []).find(f => f.status === 'failed' || f.status === 'refused');
    if (open) return `<p class="message">The list of contract types for ${e(open.network)} is being loaded (${percent(open)}%). This page shows it by itself when it is there.</p>`;
    if (bad) return `<p class="message error">The list of contract types for ${e(bad.network)} is not loaded: ${e(bad.reason || bad.status)}${bad.status === 'failed' ? ' It is tried again by itself.' : ''}</p>`;
    if (x.addresses && !x.counted) return `<p class="message">${n(x.addresses)} addresses with a contract type are loaded and can be searched. ${o.recount_running ? 'They join the consolidated total when the running count ends.' : 'Choose Recount now to add them to the consolidated total.'}</p>`;
    return '';
  }

  // While a file is being loaded or a count runs, the overview reads its figures again, as long as it is the page in view.
  function lookAgain() {
    clearTimeout(again);
    again = setTimeout(() => {
      if (current !== 'overview' || (location.hash || '').slice(1) !== 'central') return;
      if (document.hidden) lookAgain(); else show('overview', true);
    }, 15000);
  }

  function kpis(o) {
    const s = o.snapshot || {}, l = o.live || {}, layer = s.unique_addresses_by_layer || {};
    const x = o.index || {}, open = loadingFile(x);
    el('ciKpis').innerHTML = [
      [s.consolidated_unique_addresses, 'Consolidated unique addresses'], [open ? `${percent(open)}% loaded` : x.addresses || null, 'Addresses with a contract type'], [layer.labels, 'Attributed label addresses'],
      [layer.unverified, 'Unverified (MBAL) addresses'], [layer.research, 'Research observations'],
      [l.official_sanctions_addresses, 'Official sanctions addresses'], [l.quarantined, 'Quarantined records'],
    ].map(([v, t]) => `<div class="ci-kpi"><b>${typeof v === 'string' ? e(v) : n(v)}</b><span>${e(t)}</span></div>`).join('');
  }

  const RENDER = {
    async overview() {
      const [o, src, dbi, bk] = await Promise.all([api(`${B}/overview`), api(`${B}/sources`).catch(() => null), api('/api/v1/admin/database-intelligence').catch(() => null), api(`${B}/backup`).catch(() => null)]); kpis(o);
      const s = o.snapshot, st = (dbi && dbi.storage) || null, mb = v => v == null ? '—' : n(Math.round(v / 1048576)) + ' MB';
      const ring = pct => { const C = 2 * Math.PI * 46, l = Math.max(0, Math.min(100, pct)) / 100 * C;
        return `<svg width="120" height="120" role="img" aria-label="Volume ${pct}% used"><circle r="46" cx="60" cy="60" fill="none" stroke="#2a2d33" stroke-width="14"></circle>` +
          `<circle r="46" cx="60" cy="60" fill="none" stroke="#e3b25b" stroke-width="14" stroke-dasharray="${l} ${C - l}" transform="rotate(-90 60 60)"></circle>` +
          `<text x="60" y="58" text-anchor="middle" class="xv-big">${e(pct)}%</text><text x="60" y="76" text-anchor="middle" class="xv-ax">volume used</text></svg>`; };
      const extra = (dbi && dbi.counting && !st ? `<p class="hint mt">Storage figures: ${e(dbi.note)}</p>` : '') + '<div class="ci-grid mt">' +
        (src ? '<div class="ci-card"><h3>Dataset inventory</h3>' + tbl(['Dataset', 'Layer', 'Records', 'Unique addresses', 'Commercial use'], src.datasets.map(x =>
          [e(x.dataset), e(x.layer.replace(/_/g, ' ')), n(x.records), n(x.unique_addresses), e(x.commercial_use)])) + '<p class="hint">Rights and export rules per dataset are on the Data sources tab.</p></div>' : '') +
        (st ? `<div class="ci-card"><h3>Storage ${!bk ? pill('backup state not loaded') : bk.last_drill && bk.last_drill.passed ? pill('ok') + ` <small class="hint">restore test passed ${e(bk.last_drill.checked_at)}</small>` : '<span class="ci-pill warn">restore test not passed yet</span>'}</h3><div class="ds-donut">${ring(st.volume_used_pct)}` + tbl(['', ''], [['Database', mb(st.database_bytes)], ['Free volume', mb(st.volume_free_bytes)],
          ['Total volume', mb(st.volume_total_bytes)], ['Backups', mb(st.backups_bytes)]]) + '</div><p class="hint">Backup status and restore drills are on the Backup and recovery tab.</p></div>' : '') + '</div>';
      const missing = [!src && 'dataset inventory', !dbi && 'storage figures'].filter(Boolean).join(' and ');
      if (o.recount_running || loadingFile(o.index)) lookAgain();
      return indexNote(o) + (missing ? `<p class="message error">The ${missing} could not be loaded, so this view is incomplete. Open the tab again to retry.</p>` : '') +
        `<p class="hint">${s ? `Consolidated counts from the recount at ${e(s.computed_at)} (${e(s.seconds)} s).` : 'First recount is running; figures appear when it finishes.'}` +
        ` ${o.recount_running ? '<b>Recount running…</b>' : '<button class="btn secondary sm" type="button" data-ci-act="recount">Recount now</button>'}</p>` +
        '<div class="ci-grid"><div class="ci-card"><h3>Unique addresses by network</h3>' + topBars(s && s.by_network, 9) + '</div>' +
        '<div class="ci-card"><h3>Record counts (live)</h3>' + tbl(['Layer', 'Records'], [...(o.index && o.index.addresses ? [['Contract types read from the code', n(o.index.addresses)]] : []), ['Attributed labels', n(o.live.label_records)], ['MBAL (unverified)', n(o.live.mbal_records)],
          ['Research observations', n(o.live.research_observations)], ['Official sanctions addresses', n(o.live.official_sanctions_addresses)], ['Quarantined', n(o.live.quarantined)]]) +
        `<p class="hint">${e(s ? s.note : o.note)}</p></div></div>` + extra;
    },
    async search(net, addr) {
      if (!addr) return '<p class="hint">Enter one exact address above. Results keep official sanctions, attributed labels, unverified intelligence and research observations apart.</p>';
      const r = await api(`${B}/search?network=${encodeURIComponent(net)}&address=${encodeURIComponent(addr)}`);
      const layer = (cls, title, items, row) => `<div class="ci-layer ${cls}"><b>${e(title)}</b> (${items.length})${items.length ? '<ul>' + items.map(x => `<li>${row(x)}</li>`).join('') + '</ul>' : '<p class="hint">None.</p>'}</div>`;
      return `<div class="ci-card"><h3><span class="mono">${e(r.address)}</span> · ${e(r.network)}</h3>` +
        layer('official', 'Official sanctions matches', r.official_sanctions, x => `${e(x.classification)} · ${e(x.list)} · ${e(x.entity || '')}`) +
        layer('attributed', 'Attributed labels', r.attributed_labels, x => `${e(x.label)} · ${e(x.category)} · ${e(x.classification)} · confidence ${pill(x.confidence)} · ${e(x.source)}${x.exportable ? '' : ' · <span class="ci-pill warn">not exportable</span>'}`) +
        layer('unverified', 'Unverified intelligence', r.unverified_intelligence, x => `${e(x.categories.join(', '))}${x.entity ? ' · ' + e(x.entity) : ''} · ${e(x.dataset)}${x.sanctions_note ? ' · <span class="ci-pill warn">not an official sanctions match</span>' : ''}`) +
        layer('attributed', 'Contract type, read from the code', r.technical_classification || [], x => `<b>${e(x.title)}</b>: ${e(x.meaning)}${x.runs ? ` It runs the code of <span class="mono">${e(x.runs)}</span>.` : ''}${x.same_program ? ` ${n(x.same_program)} addresses run exactly this program.` : ''} ${e(x.source.name)}, as of ${e(x.as_of)}, ${e(x.licence)}`) +
        layer('research', 'Research observations', r.research_observations, x => x.text ? `${e(x.text)} <a href="${e(x.reference)}" target="_blank" rel="noopener noreferrer">Source</a> · ${e(x.licence)}` : `${e(x.dataset)} · seen ${e(x.days_seen)} day(s) ${e(x.first_day)}–${e(x.last_day)}`) +
        (Object.keys(r.same_address_on_other_evm_networks || {}).length ? '<p><b>Same address on other EVM networks:</b> ' + Object.entries(r.same_address_on_other_evm_networks).map(([k, v]) =>
          `${e(k)} (${n(v.attributed_labels)} labels, ${n(v.unverified_labels)} unverified${v.official_sanctions_match ? ', sanctions' : ''})`).join('; ') + '</p>' : '') +
        `<p class="hint">${e(r.note)}</p></div>`;
    },
    async entities() {
      return '<div class="formrow"><input class="field" id="ciEnt" placeholder="Entity or label name, e.g. Binance" maxlength="80" aria-label="Entity name"><button class="btn" type="button" data-ci-act="entities">Search entities</button></div><div id="ciEntOut" class="mt"></div>';
    },
    async categories() {
      const d = await api(`${B}/categories`);
      return tbl(['Category', 'Raises risk score', 'Attributed addresses', 'By classification', 'MBAL records (unverified)'], d.categories.map(c => [e(c.category),
        c.risk_weight ? pill(`weight ${c.risk_weight}`) : (c.service ? '<span class="hint">service context</span>' : '—'), n(c.attributed_addresses),
        Object.entries(c.attributed_by_classification).map(([k, v]) => `${e(k)} ${n(v)}`).join('<br>') || '—', n(c.unverified_mbal_records)])) + `<p class="hint">${e(d.note)}</p>`;
    },
    async sanctions() {
      const d = await api(`${B}/sanctions`);
      return '<div class="ci-grid"><div class="ci-card"><h3>Official lists</h3>' + tbl(['List', 'Unique addresses', 'Active rows', 'Entities', 'Historical', 'Licence'],
        d.lists.map(x => [e(x.source), n(x.unique_addresses), n(x.active_rows), n(x.entities), n(x.historical_rows), e(x.licence)])) + '</div>' +
        '<div class="ci-card"><h3>Recent updates</h3>' + tbl(['List', 'Retrieved', 'Status', 'Addresses', 'Added', 'Removed'], d.recent_updates.map(v => [e(v.source), e(v.retrieved_at), pill(v.status === 'success' ? 'ok' : v.status), n(v.address_count), n(v.added), n(v.removed)])) +
        `</div></div><p class="hint">${e(d.note)}</p>`;
    },
    async coverage() {
      const [d, tiers] = await Promise.all([api(`${B}/coverage`), api(`${B}/tiers`).catch(err => ({error: err.message}))]);
      const audit = d.label_audit;
      const details = audit ? '<h3>Shared labels and overlap</h3>' +
        tbl(['Measure', 'Count'], [
          ['Approved shared label records in effect', n(audit.shared_label_records)],
          ['Distinct network and address pairs with a shared label', n(audit.labelled_addresses)],
          ['Pairs with an official or independently verified label', n(audit.verified_label_addresses)],
          ['Verified pairs with a recorded source and reference', n(audit.referenced_verified_addresses)],
          ['Pairs present in more than one layer', n(audit.multi_layer_addresses)]]) +
        '<p class="hint">Each pair counts once per measure. These figures overlap. A reference records the basis for a label. Check reuse rights separately.</p>' :
        '<p class="hint">Shared label counts are unavailable for this snapshot. Choose Recount now on Overview to refresh them.</p>';
      return (tiers.error ? `<p class="message error">The tiers could not be loaded: ${e(tiers.error)}</p>` : tiersHtml(tiers)) + details + '<h3>Coverage by network</h3>' +
        '<p class="hint">' + (d.snapshot_at ? 'Recounted ' + e(d.snapshot_at) + '. ' : 'No recount yet. ') +
        'AMLPro has ' + n(d.supported_networks) + ' enabled networks. Stored observations can also cover disabled networks.</p>' +
        tbl(['Network', 'Unique addresses', 'Attributed labels', 'Contract type', 'Unverified (MBAL)', 'Research'], Object.entries(d.by_network).sort((a, b) => b[1] - a[1]).map(([k, v]) => {
          const l = d.layers_by_network[k] || {}; return [e(k), n(v), n(l.labels), n(l.code), n(l.unverified), n(l.research)]; }));
    },
    async sources() {
      const d = await api(`${B}/sources`);
      return tbl(['Dataset', 'Layer', 'Records', 'Unique addresses', 'Investigator search', 'Export', 'Class', 'Commercial use', 'Licence'], d.datasets.map(x => [e(x.dataset), e(x.layer.replace(/_/g, ' ')),
        n(x.records), n(x.unique_addresses), e(x.investigator_search), pill(x.export), e(x.class), e(x.commercial_use), e(x.licence)])) + `<p class="hint">${e(d.note)}</p>` +
        licenceHtml(d);
    },
    async imports() {
      const d = await api(`${B}/imports`), m = d.mbal || {}, v = m.verification || {};
      return '<div class="ci-grid"><div class="ci-card"><h3>MBAL import</h3>' + tbl(['Field', 'Value'], [['Status', pill(m.status)], ['Rows done', n(m.rows_done)], ['Started', e(m.started_at)], ['Finished', e(m.finished_at)],
        ['Verification', v.passed ? pill('ok') : pill('not passed')], ['Zip removed after verified backup', pill(!!(m.finalized && m.finalized.zip_deleted))]]) + '</div>' +
        '<div class="ci-card"><h3>Attribution pack versions</h3>' + tbl(['Source', 'Version', 'Rows', 'Added', 'Removed', 'Published'], d.attribution_pack_versions.map(p => [e(p.source), n(p.version), n(p.rows), n(p.added), n(p.removed), e(p.published_at)])) + '</div></div>' +
        '<div class="ci-card mt"><h3>Dataset activity (audit log)</h3>' + tbl(['When', 'Action', 'By'], d.dataset_audit.map(a => [e(a.created_at), e(a.action), e(a.actor_email)])) + '</div>';
    },
    async quarantine() {
      const d = await api(`${B}/quarantine?limit=50`);
      return '<div class="ci-card"><h3>Reasons</h3>' + bars(d.reasons) + '</div><div class="ci-card mt"><h3>First rows</h3>' +
        tbl(['Row', 'Chain', 'Address as published', 'Categories', 'Reason'], d.rows.map(r => [n(r.row_no), e(r.chain), `<span class="mono">${e(r.address)}</span>`, e(r.categories), e(r.reason)])) + `</div><p class="hint">${e(d.note)}</p>`;
    },
    async quality() {
      const d = await api(`${B}/quality`);
      return tbl(['Check', 'Result', 'Status', 'What it means'], d.checks.map(c => [e(c.check), e(c.value), pill(c.status), e(c.detail)])) + `<p class="hint">Computed ${e(d.computed_at)}.</p>`;
    },
    async backup() {
      const d = await api(`${B}/backup`), err = d.last_error, dr = d.last_drill || {};
      return '<div class="ci-grid"><div class="ci-card"><h3>Backups</h3>' + tbl(['Field', 'Value'], [['Latest backup', e(d.latest_backup || 'none')], ['Kept backups', n(d.backups)],
        ['Space used', `${mb(d.backups_bytes)} of ${mb(d.limit_bytes)}`], ['Last restore drill', dr.passed ? pill('ok') + ' ' + e(dr.checked_at) : pill('not passed')]]) + '</div>' +
        '<div class="ci-card"><h3>Last failure</h3>' + (err ? `<p><span class="ci-pill bad">${e(err.error)}</span> ${e(err.at)}</p><p>${e(err.message)}</p>` : '<p class="hint">No failure recorded.</p>') +
        `<p class="hint">${e(d.note)}</p></div></div>`;
    },
  };

  async function show(tab, quiet) {
    current = tab;
    el('ciTabs').querySelectorAll('button').forEach(b => b.setAttribute('aria-selected', String(b.dataset.ci === tab)));
    if (!quiet) el('ciBody').innerHTML = '<p class="hint">Reading from the database…</p>';
    try { const html = await RENDER[tab](el('ciNet').value, el('ciAddr').value.trim()); if (current === tab) el('ciBody').innerHTML = html; }
    catch (err) { el('ciBody').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  // Keep the exact-address lookup outside tool pages that replace their own markup.
  function installLookup() {
    const header = document.querySelector('header.top');
    if (!header) return;
    const chip = document.createElement('details');
    chip.className = 'ci-lookup';
    chip.innerHTML = `<summary class="btn secondary">Central intelligence</summary>
      <form class="formrow mt">
        <select class="field" aria-label="Lookup network" required></select>
        <input class="field address" aria-label="Exact wallet address" placeholder="Exact wallet address"
          minlength="2" maxlength="130" autocomplete="off" required>
        <button class="btn" type="submit">Look up</button>
      </form><p class="hint" role="status"></p>`;
    header.after(chip);
    const form = chip.querySelector('form');
    const network = chip.querySelector('select');
    const address = chip.querySelector('input');
    const status = chip.querySelector('p');
    let revision = 0;
    function clearResult() {
      revision++;
      status.textContent = '';
    }
    function reset() {
      clearResult();
      chip.open = false;
      form.reset();
    }
    function populate() {
      reset();
      network.replaceChildren(new Option('Choose network', ''));
      for (const net of NETS) network.add(new Option(net.name || net.id, net.id));
    }
    window.addEventListener('amlpro:networks-ready', populate);
    window.addEventListener('hashchange', reset);
    new MutationObserver(reset).observe(el('appShell'), {attributes: true, attributeFilter: ['class']});
    populate();
    form.addEventListener('input', clearResult);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      clearResult();
      const user = signedInUser;
      const key = address.value.trim();
      if (!user || !network.value || key.length < 2 || /[\s/\\]/.test(key) || key === '..') {
        status.textContent = 'Choose a network and enter one exact address.';
        return;
      }
      const request = revision;
      status.textContent = 'Checking central intelligence…';
      try {
        const {summary: s, research_observations: seen} = await api('/api/v1/intel/central/' + encodeURIComponent(network.value) + '/' + encodeURIComponent(key));
        if (request !== revision || user !== signedInUser) return;
        if (typeof s?.official_sanctions_match !== 'boolean') throw new Error('Missing sanctions result');
        status.textContent = [
          s.official_sanctions_match ? 'Official sanctions match' : 'No official sanctions match in available data',
          'Attributed labels ' + s.attributed_labels,
          'Unverified leads ' + s.unverified_labels,
          'Research observations ' + s.research_observations,
          ...(s.contract_type ? ['Contract type ' + s.contract_type] : []),
          ...(seen || []).map(x => x.text).filter(Boolean),
          'Leads are not proof. No match does not mean safe.'
        ].join(' · ');
      } catch {
        if (request === revision && user === signedInUser) status.textContent = 'Lookup unavailable. Check the network and address or retry.';
      }
    });
  }

  document.addEventListener('DOMContentLoaded', installLookup);
  document.addEventListener('DOMContentLoaded', () => {
    if (!el('ciTabs')) return;
    el('ciTabs').addEventListener('click', ev => { const b = ev.target.closest && ev.target.closest('[data-ci]'); if (b) show(b.dataset.ci); });
    el('ciGo').addEventListener('click', () => show('search'));
    el('ciAddr').addEventListener('keydown', ev => { if (ev.key === 'Enter') show('search'); });
    el('ciBody').addEventListener('click', async ev => {
      const b = ev.target.closest && ev.target.closest('[data-ci-act]'); if (!b) return;
      if (b.dataset.ciAct === 'recount') { await api(`${B}/recount`, {method: 'POST'}); show('overview'); }
      if (b.dataset.ciAct === 'entities') {
        const q = el('ciEnt').value.trim(); if (q.length < 2) return;
        el('ciEntOut').innerHTML = '<p class="hint">Searching…</p>';
        try { const d = await api(`${B}/entities?q=${encodeURIComponent(q)}`);
          el('ciEntOut').innerHTML = '<h3 style="font-size:13px">Attributed sources</h3>' + tbl(['Entity', 'Source', 'Network', 'Category', 'Labels', 'Addresses'], d.attributed.map(x => [e(x.entity), e(x.source), e(x.network), e(x.category), n(x.labels), n(x.addresses)])) +
            '<h3 style="font-size:13px">MBAL (unverified)</h3>' + tbl(['Entity', 'Addresses', 'By network'], d.unverified_mbal.map(x => [e(x.entity), n(x.addresses), Object.entries(x.by_network).map(([k, v]) => `${e(k)} ${n(v)}`).join(', ')])) +
            `<p class="hint">${e(d.note)}</p>`; }
        catch (err) { el('ciEntOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      }
    });
    const onPage = () => {
      if ((location.hash || '').slice(1) !== 'central' || typeof signedInUser === 'undefined' || !signedInUser || signedInUser.role !== 'super_admin') return;
      if (!el('ciNet').options.length) {
        const nets = (typeof NETS !== 'undefined' && NETS.length) ? NETS.map(x => x.id) : ['ethereum', 'bitcoin', 'bnb-smart-chain', 'polygon', 'avalanche-c'];
        el('ciNet').innerHTML = nets.map(x => `<option value="${e(x)}">${e(x)}</option>`).join('');
      }
      show(current);
    };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.centralUx = {RENDER, licenceHtml, tiersHtml};
})();
