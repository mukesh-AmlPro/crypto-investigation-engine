// AMLPro Crypto Investigator: investigation pages (wallet, transaction, graph,
// cross-chain, workspace, labels, network centre, sanctions, data transparency).
'use strict';
const esc = s => escapeHtml(s);
let NETS = [], NET_BY = {}, CLASSIFICATIONS = [], CATEGORIES = [];
let W = {profile: null, rows: [], page: 0, cursor: null};
const PAGE_SIZE = 25;
const PAGE_TITLES = {overview: 'Crypto Investigator', assistant: 'Investigation assistant', wallet: 'Wallet intelligence', transaction: 'Transaction investigation',
  graph: 'Auto trace', flow: 'Fund flow canvas', crosschain: 'Cross-chain correlation', history: 'Wallet history download', screen: 'Address screening', scam: 'Scam network analysis', playbooks: 'Investigation playbooks', analytics: 'Analytics', customers: 'Customers', osint: 'OSINT: public sources', control: 'Control centre', watchlist: 'Watchlist', safe: 'Safe multisig monitor', investigations: 'Saved investigations',
  cases: 'Cases', central: 'Central intelligence', labels: 'Address labels', networks: 'Network centre', sanctions: 'Sanctions data', data: 'Data transparency',
  accountSecurity: 'Account security', auditAdmin: 'Audit trail', userAdmin: 'Users'};

function notify(text, type = '') {
  const t = $('toast'); t.textContent = text; t.className = 'toast message' + (type ? ' ' + type : '');
  clearTimeout(notify.timer); notify.timer = setTimeout(() => t.classList.add('hidden'), 6000);
}
function badgeClass(band) { return 'badge b-' + String(band || 'Insufficient').split(' ')[0]; }
// "No risk finding" stays neutral: a green badge would read as "safe", which the checks cannot show.
function txRiskClass(r) { return r.band === 'Low' ? 'badge' : badgeClass(r.band); }
function txRiskHtml(network, r) {
  const link = f => /^https:\/\//.test(f.source_url || '') ? `<a class="link" href="${esc(f.source_url)}" target="_blank" rel="noopener noreferrer">${esc(f.source || 'Source')} ↗</a>` : esc(f.source || '');
  return `<p>${esc(r.explanation || '')}</p>` +
    ((r.findings || []).length ? '<div class="tablewrap">' + table(['Finding', 'Address', 'Source'], r.findings.map(f => [esc(f.text), f.address ? addrLink(network, f.address) : '—', link(f) || '—'])) + '</div>' : '') +
    ((r.checks || []).length ? '<h3 style="font-size:12px;margin-top:12px">What was checked</h3>' + '<div class="kv mt">' + r.checks.map(c => `<div><small>${esc(c.name)}</small><b>${esc(c.result)}</b></div>`).join('') + '</div>' : '') +
    (r.not_checked ? `<p class="hint">${esc(r.not_checked)}</p>` : '') + `<p class="hint">${esc(r.disclaimer || '')}</p>`;
}
function sancClass(c) { return 'badge ' + (/Confirmed|Potential|^Direct exposure/.test(c || '') ? 'b-bad' : /^No (match|direct exposure)/i.test(c || '') ? 'b-ok' : 'b-warn'); }
// Times carry their zone (timezone.js: this device's zone or UTC, chosen in the header); the server's stored UTC values are unchanged.
function fmtTime(v) { if (typeof amlproTime !== 'undefined' && amlproTime) return amlproTime.format(v); if (!v) return '—'; try { return new Date(v).toLocaleString(); } catch { return v; } }
function netName(id) { return (NET_BY[id] || {}).name || id; }
// Plain-language reasons a trace stopped reading an address history (from the backend's truncation_reasons).
const STOP_REASON = {
  per_address_page_cap_exhausted: 'page limit per address reached', trace_page_budget_exhausted: 'page limit for this trace reached',
  trace_time_budget_exhausted: 'time limit for this trace reached', address_time_budget_exhausted: 'time limit for this wallet reached', repeated_cursor: 'provider repeated a page',
  invalid_cursor: 'provider returned an invalid page pointer', provider_rate_limited: 'provider rate limit (retry later)',
  provider_error: 'provider error', provider_record_limit: 'provider record limit (older activity not listed)',
};
function stopReasons(p) {
  const parts = (p.truncation_reasons || []).map(r => STOP_REASON[r] || r.replace(/_/g, ' '));
  if (p.duplicates_removed) parts.push(`${p.duplicates_removed} repeated transfer(s) removed`);
  return parts.join('; ') || '—';
}
// What the code of this address is, from the index of open blockchain data, with a button that compares it with the code there now.
function contractTypeHtml(t) {
  if (!t) return '';
  const same = t.same_program ? `${Number(t.same_program).toLocaleString('en-IN')} address${t.same_program === 1 ? ' runs' : 'es run'} exactly this program.` : 'No common program: fewer than three addresses run it.';
  return `<div class="ind" id="wContractType"><b>Contract type: ${esc(t.title || t.kind.replace(/-/g, ' '))}</b><br>${esc(t.meaning)}${t.runs ? ` It runs the code of ${addrLink(t.network, t.runs)}${t.runs_meaning ? ': ' + esc(t.runs_meaning) : '.'}` : ''} ${esc(same)}` +
    `<br><span class="hint">${esc(t.basis)} · <a class="link" href="${esc(t.source.url)}" target="_blank" rel="noopener">${esc(t.source.name)}</a> · as of ${esc(t.as_of)} · ${esc(t.source.licence)}. ${esc(t.limits)}</span><br>` +
    `<button class="btn secondary sm mt" type="button" data-codecheck="${esc(t.address)}" data-net="${esc(t.network)}">Compare with the live code</button> <span class="hint" role="status"></span></div>`;
}
document.addEventListener('click', async ev => {
  const b = ev.target.closest && ev.target.closest('[data-codecheck]'); if (!b) return;
  const out = b.nextElementSibling; b.disabled = true; out.textContent = 'Reading the code…';
  try { const r = await api(`/api/v1/intel/central/${encodeURIComponent(b.dataset.net)}/${encodeURIComponent(b.dataset.codecheck)}/code`); out.textContent = (r.live || {}).text || r.note; }
  catch (err) { out.textContent = err.message; }
  b.disabled = false;
});
function addrLink(net, a, label) { return a ? `<button type="button" class="link mono" data-investigate="${esc(a)}" data-net="${esc(net)}" title="${esc(a)}">${esc(label || short(a))}</button>` : '—'; }
function txLink(net, h) { return h ? `<button type="button" class="link mono" data-tx="${esc(h)}" data-net="${esc(net)}" title="${esc(h)}">${esc(short(h))}</button>` : '—'; }
function table(headers, rows) {
  if (!rows.length) return '<div class="empty">No records</div>';
  return '<table><thead><tr>' + headers.map(h => `<th scope="col">${esc(h)}</th>`).join('') + '</tr></thead><tbody>' +
    rows.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</tbody></table>';
}
function fillNetworkSelect(id, includeDetect) {
  const el = $(id); if (!el) return;
  el.innerHTML = (includeDetect ? '<option value="">Detect network…</option>' : '') +
    NETS.map(n => `<option value="${esc(n.id)}">${esc(n.name)}${n.implementation_status === 'PARTIAL' ? ' (limited)' : ''}</option>`).join('');
}
async function downloadPost(path, body, fallbackName) {
  const r = await apiRaw(path, {method: 'POST', body: JSON.stringify(body)});
  if (!r.ok) { let d = {}; try { d = await r.json(); } catch {} throw new Error(errorText(d, r.status)); }
  const name = (r.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || fallbackName;
  const blob = await r.blob(); const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url);
  return r.headers;
}
async function downloadGet(path, fallbackName) {
  const r = await apiRaw(path);
  if (!r.ok) { let d = {}; try { d = await r.json(); } catch {} throw new Error(errorText(d, r.status)); }
  const blob = await r.blob(); const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = fallbackName; a.click(); URL.revokeObjectURL(url);
}

// ------------------------------------------------------------------ routing
function showPage() {
  let name = (location.hash || '#overview').slice(1);
  if (!document.querySelector(`.page[data-page="${name}"]`)) name = 'overview';
  document.querySelectorAll('.page').forEach(p => p.classList.toggle('active', p.dataset.page === name));
  document.querySelectorAll('.nav a').forEach(a => a.classList.toggle('active', a.getAttribute('href') === '#' + name));
  $('pageTitle').textContent = PAGE_TITLES[name] || 'Crypto Investigator';
  const loaders = {networks: loadNetworks, data: loadDataSources, sanctions: loadSanctions, watchlist: loadWatchlist,
                   investigations: loadInvestigations, labels: loadLabels, overview: loadOverview};
  if (loaders[name]) loaders[name]().catch(e => loadFailed(name, e));
  if (ADMIN_PAGES.includes(name) && signedInUser && signedInUser.role !== 'super_admin') noAccess(name);
  window.scrollTo(0, 0);
}
// A page that could not load says so where its records would be: an empty box reads as "nothing found".
const LOAD_TARGETS = {networks: ['ncTable', 'Network status'], data: ['dsTable', 'The data source list'], sanctions: ['snKv', 'Sanctions list status'],
  watchlist: ['wlTable', 'Your watchlist'], investigations: ['invTable', 'Saved investigations'], labels: ['lbTable', 'Address labels']};
function loadFailed(name, err) {
  notify(err.message, 'error');
  const [id, what] = LOAD_TARGETS[name] || [];
  if (id && $(id)) $(id).innerHTML = `<div class="message error" style="grid-column:1/-1">${what} could not be loaded, so do not read this as empty or clear. ${esc(err.message)} Open this page again to retry.</div>`;
}
const ADMIN_PAGES = ['central', 'control', 'auditAdmin', 'userAdmin'];
function noAccess(name) {
  const page = document.querySelector(`.page[data-page="${name}"]`);
  if (!page.querySelector('[data-no-access]')) page.insertAdjacentHTML('afterbegin', '<div class="message error" data-no-access>Only the Super Admin can open this page, so nothing here is loaded. Ask your administrator if you need it.</div>');
}
window.addEventListener('hashchange', showPage);
document.addEventListener('click', e => {
  const inv = e.target.closest('[data-investigate]');
  if (inv) { e.preventDefault(); investigateWallet(inv.dataset.net, inv.dataset.investigate); return; }
  const tx = e.target.closest('[data-tx]');
  if (tx) { e.preventDefault(); investigateTx(tx.dataset.net, tx.dataset.tx); }
});

async function initIntel() {
  const account = signedInUser;
  const lists = api('/api/v1/labels?limit=0'); lists.catch(() => {});  // asked for together with the networks; used below
  try {
    const d = await api('/api/v1/chains');
    if (account !== signedInUser) return;
    NETS = d.networks; NET_BY = Object.fromEntries(NETS.map(n => [n.id, n]));
    window.dispatchEvent(new Event('amlpro:networks-ready'));
    $('apiState').textContent = 'API connected';
    ['txNetwork', 'trNetwork', 'ccSrcNet', 'ccDstNet', 'wlNetwork', 'lbNetwork', 'snNetwork'].forEach(id => fillNetworkSelect(id, false));
    fillNetworkSelect('walletNetwork', true);
    if (typeof initFlowCanvas === 'function') initFlowCanvas();
  } catch (e) {
    if (account !== signedInUser) return;
    $('apiState').textContent = 'API unavailable'; notify(e.message, 'error');
  }
  // Only the label editor needs the catalogue. A slow response must not delay routing or keyboard access.
  const admin = signedInUser && signedInUser.role === 'super_admin';
  document.querySelectorAll('.admin-only').forEach(el => el.classList.toggle('hidden', !admin));
  showPage();
  // A search started on the public website continues here after sign-in.
  let pending = null; try { pending = sessionStorage.getItem('amlpro_pending_search'); sessionStorage.removeItem('amlpro_pending_search'); } catch {}
  if (pending) { location.hash = '#overview'; $('quickInput').value = pending; $('quickForm').requestSubmit(); }
  try {
    const l = await lists;
    if (account !== signedInUser) return;
    CLASSIFICATIONS = l.classifications; CATEGORIES = l.categories;
    $('lbClass').innerHTML = CLASSIFICATIONS.map(c => `<option>${esc(c)}</option>`).join('');
    $('lbCategory').innerHTML = CATEGORIES.map(c => `<option>${esc(c)}</option>`).join('');
  } catch {}
}

// ------------------------------------------------------------------ overview + quick search
async function loadOverview() {
  const [chains, sanc, wl, inv] = await Promise.all([api('/api/v1/chains'), api('/api/v1/intel/sanctions/status'),
    api('/api/v1/workspace/watchlist'), api('/api/v1/workspace/investigations')]);
  const live = chains.networks.filter(n => n.runtime_status === 'LIVE').length;
  $('statNetworks').textContent = chains.count;
  $('statLive').textContent = live ? `${live} verified LIVE` : 'Not yet verified against live sources';
  $('statSanctions').textContent = sanc.last_successful_update ? sanc.active_addresses : 'Not loaded';
  $('statSanctionsNote').textContent = sanc.last_successful_update ? `OFAC published ${sanc.last_successful_update.publish_date || '?'}${sanc.stale ? ' · STALE' : ''}` : 'Admin: Sanctions data → Update';
  $('statAlerts').textContent = wl.items.filter(i => i.alert).length;
  $('statWatch').textContent = `${wl.items.length} watched addresses`;
  $('statInv').textContent = inv.total ?? 'Unavailable';
}
// Networks whose transaction identifiers have the shape of q (EVM and Aptos: 0x + 64 hex; UTXO and others: 64 hex).
function txNetworksFor(q) {
  if (/^0x[0-9a-fA-F]{64}$/.test(q)) return NETS.filter(n => n.family === 'EVM' || n.id === 'aptos');
  if (/^[0-9a-fA-F]{64}$/.test(q)) return NETS.filter(n => ['bitcoin', 'litecoin', 'dogecoin', 'bitcoin-cash', 'tron', 'cardano', 'xrp-ledger', 'stellar', 'cosmos', 'monero'].includes(n.id));
  return NETS;
}
$('quickForm').addEventListener('submit', async e => {
  e.preventDefault(); const q = $('quickInput').value.trim(); $('quickChoices').innerHTML = '';
  try {
    const d = await api('/api/v1/chains/detect/' + encodeURIComponent(q));
    const txNets = txNetworksFor(q);
    const walletButtons = d.candidates.map(c => `<button class="btn secondary" type="button" data-investigate="${esc(q)}" data-net="${esc(c.id)}">${esc(c.name)}</button>`).join('');
    const txButtons = txNets.map(n => `<button class="btn secondary" type="button" data-tx="${esc(q)}" data-net="${esc(n.id)}">${esc(n.name)}</button>`).join('');
    // 0x + 64 hex is both a Sui/Aptos address and an EVM/Aptos transaction hash: offer both, never guess.
    const ambiguousTx = d.candidates.length && /^0x[0-9a-fA-F]{64}$/.test(q);
    if (d.candidates.length === 1 && !ambiguousTx) return investigateWallet(d.candidates[0].id, q);
    if (d.candidates.length) {
      msg($('quickMessage'), ambiguousTx ? 'This value can be a wallet address or a transaction hash. Choose what to open:'
        : 'This address format matches several networks. Choose one:', '');
      $('quickChoices').innerHTML = ambiguousTx
        ? `<p class="hint">Wallet address on:</p>${walletButtons}<p class="hint">Transaction hash on:</p>${txButtons}` : walletButtons;
      return;
    }
    msg($('quickMessage'), 'Not a recognised wallet address. If this is a transaction hash, choose its network:', '');
    $('quickChoices').innerHTML = txButtons;
  } catch (err) { msg($('quickMessage'), err.message, 'error'); }
});

// ------------------------------------------------------------------ wallet intelligence
$('walletForm').addEventListener('submit', e => { e.preventDefault(); investigateWallet($('walletNetwork').value, $('walletAddress').value.trim()); });
async function investigateWallet(network, address, traceHops = 0) {
  location.hash = '#wallet'; $('walletAddress').value = address;
  if (!network) {
    const d = await api('/api/v1/chains/detect/' + encodeURIComponent(address)).catch(e => ({candidates: [], error: e.message}));
    if (!d.candidates.length) { msg($('walletMessage'), 'Address format not recognised for any supported network.', 'error'); return; }
    network = d.candidates[0].id;  // most likely network first; the others stay one click away in the list
    if (d.candidates.length > 1) msg($('walletMessage'), `Investigating on ${d.candidates[0].name || network}. This address format is also valid on ${d.candidates.length - 1} other network(s); choose one in the list to check it there.`, '');
  }
  $('walletNetwork').value = network; currentNetwork = network;
  $('walletGo').disabled = true; $('walletGo').textContent = 'Investigating…';
  msg($('walletMessage'), `Retrieving ${netName(network)} data, screening and analysing…`, '');
  try {
    const p = await api(`/api/v1/intel/wallet/${encodeURIComponent(network)}/${encodeURIComponent(address)}?pages=${$('walletPages').value}&trace_hops=${traceHops}`);
    W = {profile: p, rows: p.transfers || [], page: 0, cursor: p.coverage.next_cursor};
    renderWallet(p); $('walletMessage').classList.add('hidden');
  } catch (err) { msg($('walletMessage'), err.message, 'error'); $('walletResult').classList.add('hidden'); }
  finally { $('walletGo').disabled = false; $('walletGo').textContent = 'Investigate wallet'; }
}
function incidentTable(network, matches, empty) {
  if (!matches || !matches.length) return `<p class="hint">${esc(empty)}</p>`;
  return table(['Incident type', 'Match', 'Address', 'Transaction', 'Reviewed', 'Sources'], matches.map(x => [
    esc(x.scam_type), esc(x.match_type), addrLink(network, x.address), x.tx_hash ? txLink(network, x.tx_hash) : '—', esc(fmtTime(x.reviewed_at)),
    (x.evidence_urls || []).filter(u => /^https?:\/\//i.test(u)).map(u => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer nofollow">Source</a>`).join(', ') || 'No source URL supplied'])) +
    '<p class="hint">Community reports reviewed by a Super Admin. Check the linked on-chain evidence and sources; a report does not establish identity or ownership.</p>';
}
// Issuer freeze status (Tether / Circle), read from the token contracts. The same networks as backend/app/intel/stablecoin_freeze.py (a test compares them).
const FREEZE_NETWORKS = ['ethereum', 'tron', 'avalanche-c', 'celo', 'arbitrum-one', 'optimism', 'polygon', 'ink', 'sonic', 'unichain', 'worldchain', 'zksync-era'];
function freezeHtml(d) {
  const rows = (d.checks || []).map(c => {
    const state = c.frozen === true ? '<b class="bad">Frozen</b>' : c.frozen === false ? '<span class="good">Not frozen</span>' : '<span class="hint">Unknown</span>';
    return `<span class="freeze-chip ${c.frozen === true ? 'on' : ''}">${esc(c.token)} · ${esc(c.issuer)}: ${state}</span>`;
  }).join(' ');
  return `<p><b>Stablecoin freeze:</b> ${rows}</p><p class="hint">${esc(d.note || '')}</p>`;
}
async function stablecoinFreezeFor(network, address) {
  const box = document.getElementById('wFreeze');
  if (!box) return;
  if (!FREEZE_NETWORKS.includes(network)) { box.innerHTML = ''; return; }
  box.innerHTML = '<p class="hint">Checking Tether / Circle freeze status…</p>';
  try {
    const d = await api(`/api/v1/intel/stablecoin-freeze/${encodeURIComponent(network)}/${encodeURIComponent(address)}`);
    if (document.getElementById('wFreeze') !== box) return;
    box.innerHTML = freezeHtml(d);
  } catch (e) {
    box.innerHTML = `<p class="hint">Stablecoin freeze status unavailable: ${esc(e.message || e)}</p>`;
  }
}
function formatTraceSampleValue(v) {
  let asset = v?.asset || 'asset';
  if (v?.contract) asset += ' (' + v.contract + ')';
  if (v?.token_id != null && v.token_id !== '') asset += ' #' + v.token_id;
  const amount = v?.amount != null ? v.amount + ' ' + asset : 'amount unavailable';
  const denominator = v?.seed_outgoing_sample != null && v.seed_outgoing_sample !== ''
    ? v.seed_outgoing_sample + ' ' + asset + ' seed outgoing sample'
    : 'seed outgoing sample unavailable';
  const weight = v?.value_weight_pct != null ? ' · ' + v.value_weight_pct + '% per-asset sample weight' : ' · unweighted';
  const detail = v?.unweighted_reason || (v?.time_order_checked === false ? 'Timestamp order unverified.' : '');
  return amount + ' terminal-transfer sample / ' + denominator + weight + (detail ? ' · ' + detail : '');
}
// S7.16: direct exposure percentages, one category per transfer, per direction and asset
// The busiest 24 hours of each token and direction. Plain facts: no limit is judged (S7.15).
function velocityHtml(rows, network) {
  return `<details class="mt"><summary>Busiest ${esc(rows[0].window_hours)} hours of each token</summary>` +
    table(['Token', 'Direction', 'Transfers', 'Amount', 'Share of what was read', 'Window', 'Transactions'], rows.map(r => [esc(r.asset) + (r.contract ? `<br><small class="mono" title="${esc(r.contract)}">${esc(short(r.contract))}</small>` : ''),
      r.direction === 'in' ? 'Incoming' : 'Outgoing', esc(r.transfers), esc(r.amount), esc(r.share_of_read_percent) + '%', esc(fmtTime(r.from)) + '<br>' + esc(fmtTime(r.to)),
      r.transaction_hashes.slice(0, 5).map(h => txLink(network, h)).join('<br>') + (r.transaction_hashes.length > 5 ? '<br>and more' : '')])) +
    '<p class="hint">One transfer is counted once, also when a source lists it as a payment and again as an internal call.</p></details>';
}
// Do the transfers explain the balance? Fees are named apart, and an unknown amount is counted, never added as zero (S2.17).
function balanceCheckHtml(p) {
  const c = p.balance_check, unknown = p.unknown_amounts || [], say = v => v == null ? 'unknown' : `${esc(v)} ${esc(c.asset)}`;
  const word = c && {MATCHES: 'Matches the balance', DIFFERENT: 'Does not match the balance', NOT_CHECKED: 'Not compared with the balance'}[c.state];
  return (word ? `<details class="mb"${c.state === 'DIFFERENT' ? ' open' : ''}><summary><strong>${word}</strong></summary><p class="hint">${esc(c.detail)}</p>` +
      `<p class="hint">In ${say(c.in)} − out ${say(c.out)} − fees ${say(c.fees)} = ${say(c.expected)}. Balance: ${say(c.balance)}.</p></details>` : '') +
    (unknown.length ? `<p class="hint">In no total below, because the amount is unknown: ${unknown.slice(0, 10).map(u => `${esc(u.transfers)} × ${esc(u.asset)}`).join(', ')}${unknown.length > 10 ? ' and more' : ''}.</p>` : '');
}
function exposureBreakdownHtml(b, network) {
  if (!b) return '';
  const transfersHtml = s => {
    const named = Object.entries(s.by_category).filter(([c, v]) => c !== 'unknown' && (v.transactions || []).length);
    if (!network || !named.length) return '';
    return '<details><summary class="hint">Transfers behind these shares</summary>' + named.map(([c, v]) => `<p class="hint"><b>${esc(c)}</b>: ${v.transactions.map(h => txLink(network, h)).join(', ')}` +
      `${v.transfers > v.transactions.length ? ` and others (${esc(v.transfers)} transfers in all)` : ''}</p>`).join('') + '</details>';
  };
  const rows = [];
  for (const [side, label] of [['source_of_funds', 'Source (in)'], ['use_of_funds', 'Use (out)']]) {
    for (const [asset, s] of Object.entries(b[side] || {})) {
      const cats = Object.entries(s.by_category).sort((x, y) => y[1].value - x[1].value)
        .map(([c, v]) => `${esc(c)} ${v.share_pct === null ? '—' : esc(v.share_pct) + '%'}` +
          (v.by_entity ? ' <span class="hint">(' + Object.entries(v.by_entity).slice(0, 3).map(([n, x]) => `${esc(n)} ${esc(x.share_pct)}%`).join(', ') + ')</span>' : '')).join(' · ');
      rows.push([esc(label), esc(asset), esc(s.total) + ` <span class="hint">(${esc(s.transfers)} transfers)</span>`, cats + transfersHtml(s)]);
    }
  }
  if (!rows.length) return '';
  const win = (b.windows || []).flatMap(w => w.by_direction_asset.map(x => [`Last ${esc(w.days)} days`, x.direction === 'in' ? 'Source (in)' : 'Use (out)', esc(x.asset),
    `${esc(x.total)} <span class="hint">(${esc(x.transfers)})</span>`, x.sanctioned_or_high_risk_pct === null ? '—' : esc(x.sanctioned_or_high_risk_pct) + '%',
    x.unknown_pct === null ? '—' : esc(x.unknown_pct) + '%']));
  const winHtml = win.length ? '<details><summary class="hint">Exposure over time</summary>' +
    table(['Window', 'Direction', 'Asset', 'Denominator', 'Sanctioned or high-risk', 'Unknown'], win) +
    `<p class="hint">Transfers without a date are left out of every window (${esc(b.windows[0].undated_transfers_excluded)} here).</p></details>` : '';
  // S7.16.06
  const pct = (s, k) => !s || s[k] === null ? '—' : esc(s[k]) + '%';
  const all = b.in_out_comparison || [], cmp = all.filter(c => c.incoming && c.outgoing), oneWay = all.length - cmp.length;
  const cmpHtml = all.length ? '<details><summary class="hint">Incoming compared with outgoing</summary>' +
    (cmp.length ? table(['Asset', 'High-risk in', 'High-risk out', 'Unknown in', 'Unknown out', 'Reading'], cmp.map(c => [esc(c.asset), pct(c.incoming, 'sanctioned_or_high_risk_pct'),
      pct(c.outgoing, 'sanctioned_or_high_risk_pct'), pct(c.incoming, 'unknown_pct'), pct(c.outgoing, 'unknown_pct'), esc(c.reading)])) : '') +
    (oneWay ? `<p class="hint">${esc(oneWay)} asset${oneWay === 1 ? '' : 's'} moved in one direction only in this sample, so there is nothing to compare.</p>` : '') +
    '<p class="hint">Share of sampled value sent to or received from sanctioned or high-risk labelled addresses. It shows direction, not intent.</p></details>' : '';
  return '<p class="hint"><b>Direct exposure by value</b></p>' + (globalThis.riskViz ? globalThis.riskViz.exposure(b) : '') + table(['Direction', 'Asset', 'Denominator', 'Share by category'], rows) + cmpHtml + winHtml +
    `<p class="hint">${esc(b.note)}</p>`;
}
function txAddr(a) { return `<span class="mono">${esc(short(a))}</span>`; }
// S3.15.04: the transfers behind each hop of an exposure path
function pathEvidenceHtml(x) {
  const st = x.path_evidence || [];
  if (!st.length) return '';
  return '<details><summary class="hint">Transfers on this path</summary>' + st.map((s, i) => `<div class="hint">Hop ${i + 1}: ${esc(short(s.from))} → ${esc(short(s.to))}: ` +
    (s.transfers.length ? s.transfers.map(t => `${txLink(G.network, t.tx_hash)} ${esc(t.amount)} ${esc(t.asset)}`).join(', ') : 'no transfer recorded') +
    (s.more ? ` (+${esc(s.more)} more)` : '') + '</div>').join('') + '</details>';
}
// S3.11.02: how well the retrieved records support a path, with the reasons for each transfer
function pathConfidenceHtml(c, rule) {
  if (!c) return '';
  return `<details style="max-width:16rem"><summary class="hint">Path confidence: <b>${esc(c.level)}</b></summary>` +
    c.hops.map((h, i) => `<div class="hint">${i + 1}. ${esc(short(h.from))} → ${esc(short(h.to))}: <b>${esc(h.level)}</b>. ${h.reasons.map(esc).join(' ')}</div>`).join('') +
    (c.uncertainty ? pathUncertaintyHtml(c.uncertainty) : '') + `<p class="hint">${esc(rule)}</p></details>`;
}
// S3.18: per step what is certain, what is only an upper bound and what was not read
function pathUncertaintyHtml(u) {
  return `<p><b>What the whole path shows</b><br>${esc(u.statement)}</p>` + u.legs.map((l, i) => `<div class="hint">${i + 1}. Certain: ${l.transfers ? `${esc(l.transfers)} transfer(s)${l.certain.length ? ', ' + esc(l.certain.join(', ')) : ', no amount known'}` : 'no transfer recorded'}. ` +
    `From the start at most: ${esc(l.at_most.join(', ') || 'unknown')}.${l.mixed ? ' Mixed with money from others.' : ''}${l.unread.length ? ' Not known: ' + l.unread.map(esc).join(' ') : ''}</div>`).join('');
}
// S3.22: first funder and exchange endpoints
function fundingHtml(p) {
  const f = p.first_funder, ex = p.exchange_endpoints || [], ro = p.research_observation;
  let h = '';
  if ((p.mbal_labels || []).length) h += '<p><b>MBAL research dataset:</b> ' + p.mbal_labels.map(x => esc(x.categories.join(', ')) + (x.entity ? ' · ' + esc(x.entity) : '') +
    (x.sanctions_note ? ` <span class="badge b-warn" title="${esc(x.sanctions_note)}">unverified, not an official sanctions match</span>` : '')).join('; ') +
    ' <span class="hint">(lead, not proof; licence unverified)</span></p>';
  if ((p.entity_groups || []).length) h += `<p><b>In your entity groups:</b> ${p.entity_groups.map(g => esc(g.name) + ' <span class="hint">(' + esc(g.basis) + ')</span>').join('; ')}</p>`;
  if (ro) h += `<p class="hint"><b>Research dataset:</b> seen in <a class="link" href="${esc(ro.source_url)}" target="_blank" rel="noopener">${esc(ro.source)}</a> ` +
    `on ${esc(ro.days_seen)} day(s) between ${esc(ro.first_day)} and ${esc(ro.last_day)} (year-day), ${esc(ro.total_income_btc)} BTC received in total. ${esc(ro.note)}</p>`;
  if (f) h += `<p><b>${f.scope.startsWith('first') ? 'First funder' : 'Earliest funder in sample'}:</b> ${addrLink(p.network, f.address)} ` +
    `<span class="hint">${esc(f.amount)} ${esc(f.asset)} on ${esc(fmtTime(f.timestamp))}</span>` +
    (f.sanctions_match ? ' <span class="badge b-bad">sanctions match</span>' : '') +
    (f.labels.length ? ` <span class="hint">${f.labels.map(l => esc(l.label)).join(', ')}</span>` : '') +
    `<br><span class="hint">${esc(f.scope)}. ${esc(f.note)}</span></p>`;
  if (ex.length) h += '<p class="hint"><b>Exchange endpoints</b> (where a preservation or information request could go)</p>' +
    table(['Address', 'Exchange', 'Deposits from wallet', 'Withdrawals to wallet', 'Label confidence'],
      ex.map(x => [addrLink(p.network, x.address), esc(x.exchange.join(', ')), x.deposits_from_wallet, x.withdrawals_to_wallet,
        `<span class="badge ${x.confidence === 'high' ? '' : 'b-warn'}">${esc(x.confidence)}</span> <span class="hint">${esc(x.basis)}</span>`]));
  const dp = (p.destination_priority || {}).destinations || [];
  if (dp.length) h += '<details><summary class="hint"><b>Where to look next</b> (outgoing destinations in order of work)</summary>' +
    table(['Destination', 'Points', 'Why', 'Transfers', 'Last sent'], dp.map(x => [addrLink(p.network, x.address), x.points,
      x.reasons.map(esc).join('<br>'), x.transfers, esc(fmtTime(x.last_sent))])) + `<p class="hint">${esc(p.destination_priority.note)}</p></details>`;
  return h;
}
// S7.17.01: the workspace's own review policy
function policyCheckHtml(c) {
  if (!c) return '';
  return `<p><b>Your policy (${esc(String(c.jurisdiction).toUpperCase())}, v${esc(c.policy_version)}):</b> ` +
    (c.review_required ? `<span class="badge b-warn">Review required</span> <span class="hint">${c.reasons.map(esc).join('; ')}</span>`
      : '<span class="badge">No review trigger</span>') + ` <span class="hint">${esc(c.note)}</span></p>`;
}
// S3.15.01: whose funds left in one outgoing transfer, under three accounting models
function fundModelsHtml() {
  return '<details class="mt"><summary class="hint"><b>Whose funds left? Split one outgoing transfer by source</b></summary><div class="formrow mt">' +
    '<input class="field address" id="wFmTx" placeholder="Outgoing transaction hash" maxlength="160" style="flex:1" aria-label="Outgoing transaction hash">' +
    '<input class="field" id="wFmAsset" placeholder="Asset, e.g. USDT" maxlength="40" style="width:130px" aria-label="Asset">' +
    '<button class="btn secondary" type="button" id="wFmBtn">Compare models</button></div><div id="wFmOut" aria-live="polite"></div></details>';
}
// S7.20.02: check a recipient for address poisoning before this wallet pays it
function recipientCheckHtml() {
  return '<details class="mt"><summary class="hint"><b>Before paying from this wallet: check the recipient</b></summary><div class="formrow mt">' +
    '<input class="field address" id="wRcAddr" placeholder="Recipient address" maxlength="130" style="flex:1" aria-label="Recipient address">' +
    '<button class="btn secondary" type="button" id="wRcBtn">Check recipient</button></div><div id="wRcOut" aria-live="polite"></div></details>';
}
// S7.16.04: the workspace's own risk-tier list (raises attention only)
function workspaceTierHtml(t) {
  return (t ? `<p><b>Workspace risk tier:</b> <span class="badge b-warn">${esc(t.tier)}</span> <span class="hint">${esc(t.reason)}</span></p>` : '') +
    '<div class="formrow"><label class="hint" for="wTierSel">Workspace tier</label><select id="wTierSel"><option>watch</option><option>elevated</option><option>high</option><option>block-review</option></select>' +
    '<input id="wTierReason" placeholder="Reason (your policy or case reference)" maxlength="500"><button class="btn secondary" type="button" id="wTierSave">Set tier</button></div>' +
    '<p class="hint">Private to your workspace. Tiers only raise attention; they never lower a sanctions result, label or score.</p>';
}
function traceSampleLinks(network, finding) {
  const links = (hashes, separator = ', ') => (hashes || []).map(hash => txLink(network, hash)).join(separator);
  const path = (finding.path || []).map(address => addrLink(network, address)).join(' → ');
  const values = (finding.value_by_asset || []).map(v => {
    const witness = links(v.path_tx_hashes, ' → ');
    const terminal = links(v.tx_hashes), seed = links(v.seed_tx_hashes);
    return '<details><summary>' + esc(formatTraceSampleValue(v)) + '</summary>' +
      (witness ? '<p>Supporting path: ' + witness + '</p>' : '') +
      (terminal ? '<p>Terminal sample: ' + terminal + '</p>' : '') +
      (seed ? '<p>Seed outflows: ' + seed + '</p>' : '') + '</details>';
  });
  return (path ? '<p>' + path + '</p>' : '') + (values.join('') || 'No comparable amount');
}
function renderTraceExposure(network, trace) {
  const findings = Array.isArray(trace.findings) ? trace.findings : [];
  const rows = findings.map(f => [
    addrLink(network, f.address),
    esc([f.classification, ...(f.labels || [])].filter(Boolean).join(' · ') || 'Flagged in trace sample'),
    esc(f.hop),
    traceSampleLinks(network, f)
  ]);
  const sources = (trace.sources || []).map(s => {
    const name = esc(s.source || 'Provider');
    return s.source_url && /^https:\/\//i.test(s.source_url)
      ? `<a class="link" href="${esc(s.source_url)}" target="_blank" rel="noopener noreferrer">${name}</a>` : name;
  }).join(', ') || 'Source metadata unavailable';
  return '<section class="mt"><h3 style="font-size:12px">Indirect trace exposure</h3>' +
    `<p class="hint">Trace coverage: ${esc(trace.status)} · up to ${esc(trace.max_hops)} hops. ${esc(trace.note || '')}</p>` +
    `<p class="hint">Trace sources: ${sources}</p>` +
    (findings.length ? table(['Address', 'Observed indicator', 'Hops', 'Path, sample weight and evidence transactions'], rows) :
      '<p class="notice">No flagged indirect counterparties were found in this retrieved trace sample. Partial coverage can omit paths.</p>') +
    '</section>';
}
// S7.15.08: a low score on a new or barely read wallet is missing information, not reassurance.
function historyNotice(h) { return h && h.text ? `<div class="notice"><b>Limited history.</b> ${esc(h.text)}</div>` : ''; }
function walletRiskNotice(sanctions) {
  if (sanctions?.classification === 'Insufficient data' || sanctions?.dataset_available === false) {
    return '<p class="notice">Sanctions coverage is incomplete. A risk score can still reflect other evidence. Review the list status before making a decision.</p>';
  }
  if (sanctions?.dataset_stale === true) {
    return '<p class="notice">The OFAC SDN snapshot is outdated. Verify OFAC matches against the latest list.</p>';
  }
  return '';
}

function renderWallet(p) {
  $('walletResult').classList.remove('hidden');
  $('wTitle').textContent = `${p.network_name} wallet`; $('wAddress').textContent = p.address;
  const bal = p.balance || {}; const cov = p.coverage || {};
  const kv = [['Network', p.network_name], ['Balance', bal.error ? 'Unavailable' : `${bal.balance ?? '—'} ${bal.asset || ''}`],
    ['Tokens held', bal.tokens ? bal.tokens.length : '—'], ['Transactions (sample)', p.transaction_count_in_sample],
    ['First seen (sample)', fmtTime(p.first_seen_in_sample)], ['Last seen (sample)', fmtTime(p.last_seen_in_sample)],
    ['Counterparties', p.counterparties.length], ['History', cov.complete_history ? 'Complete' : (p.transaction_count_in_sample ? 'Recent sample' : cov.history_error ? 'Unavailable' : 'Recent sample')]];
  $('wKv').innerHTML = kv.map(([k, v]) => `<div><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('');
  // Risk
  const r = p.risk; $('wRiskBadge').className = badgeClass(r.band);
  $('wRiskBadge').textContent = r.band + (r.score != null ? ` · ${r.score}` : '');
  const FACTOR = {sanctions: 'Sanctions', exposure: 'Direct / trace exposure', behaviour: 'Behaviour', attribution: 'Attribution',
    source_reliability: 'Data coverage', relationships: 'Relationships', recency: 'Recency'};
  $('wRisk').innerHTML = historyNotice(p.history_notice) + walletRiskNotice(p.sanctions) + (globalThis.riskViz ? globalThis.riskViz.waterfall(r) : '') + table(['Factor', 'Weight', 'Score', 'Explanation'], r.factors.map(f =>
    [esc(FACTOR[f.factor] || f.factor), f.weight + '%', f.available ? esc(f.score) : 'n/a', esc(String(f.explanation).replace(/\b([a-z]+)_([a-z_]+)\b/g, (m) => m.replace(/_/g, ' ')))])) +
    r.overrides.map(o => `<div class="notice">${esc(o)}</div>`).join('') + (r.sensitivity ? `<p class="hint"><b>How firm is this band?</b> ${esc(r.sensitivity.text)}</p>` : '') + `<p class="hint">${esc(r.disclaimer)} Methodology ${esc(r.methodology_version)}.</p>`;
  // Sanctions & exposure
  const s = p.sanctions; $('wSancBadge').className = sancClass(s.classification); $('wSancBadge').textContent = s.classification;
  const matches = (s.confirmed || []).concat(s.potential || []).map(m => `<div class="ind on"><b>${esc(m.entity_name)}</b> · ${esc(m.source)} · ${esc((m.programs || []).join(', '))}<br><span class="hint">Listed as ${esc(m.currency_code)} address on ${esc((m.listed_networks || []).join(', '))}. ${esc(m.reason || '')}</span> <a class="link" href="${esc(m.source_url)}" target="_blank" rel="noopener">source</a></div>`).join('');
  const ex = p.exposure;
  const L = s.list || {};
  const listLine = L.last_successful_sync
    ? `<p class="hint">Screened against <a class="link" href="${esc(L.source_url)}" target="_blank" rel="noopener">${esc(L.source)}</a> · last synced ${esc(fmtTime(L.last_successful_sync))}${L.publication_date ? ' · published ' + esc(L.publication_date) : ''}</p>`
    : '';
  const listWarn = L.warning ? `<div class="notice">${esc(L.warning)}</div>` : '';
  $('wSanctions').innerHTML = listWarn + matches + (s.note ? `<p class="hint">${esc(s.note)}</p>` : '') + listLine +
    `<p><b>Exposure:</b> ` + (ex.direct_high_risk.length && !ex.direct_sanctioned.length
      ? `<span class="badge b-warn">${ex.direct_high_risk.length} high-risk counterparties · ${esc(ex.classification)}</span>`
      : `<span class="${sancClass(ex.classification)}">${esc(ex.classification)}</span>`) + `</p>` +
    (ex.direct_sanctioned.length ? table(['Counterparty', 'Result', 'Entity'], ex.direct_sanctioned.map(d => [addrLink(p.network, d.address), esc(d.classification), esc(d.entities.join(', '))])) : '') +
    (ex.direct_high_risk.length ? '<p class="hint">High-risk labelled counterparties:</p>' + table(['Counterparty', 'Labels'], ex.direct_high_risk.map(d => [addrLink(p.network, d.address), esc(d.labels.join(', '))])) : '') +
    policyCheckHtml(p.policy_check) + fundingHtml(p) + exposureBreakdownHtml(p.exposure_breakdown, p.network) + workspaceTierHtml(p.workspace_risk_tier) + recipientCheckHtml() + fundModelsHtml() +
    `<p class="hint">${esc(ex.indirect)}</p>` +
    (p.trace_exposure ? renderTraceExposure(p.network, p.trace_exposure) :
      '<button class="btn secondary" type="button" id="wTraceExposure">Calculate indirect exposure (2-hop trace)</button><p class="hint">Optional additional public-source history queries. This does not establish ownership or complete history.</p>') +
    '<div id="wFreeze" aria-live="polite"></div>';
  if (!p.trace_exposure) $('wTraceExposure').addEventListener('click', () => investigateWallet(p.network, p.address, 2));
  $('wFmBtn').addEventListener('click', async () => {
    const b = $('wFmBtn'), h = $('wFmTx').value.trim(), a = $('wFmAsset').value.trim();
    if (!h || !a) return notify('Give the outgoing transaction hash and the asset.', 'error');
    b.disabled = true;
    const output = $('wFmOut');
    output.textContent = '';
    try { const r = await api(`/api/v1/intel/fund-models/${encodeURIComponent(p.network)}/${encodeURIComponent(p.address)}?tx_hash=${encodeURIComponent(h)}&asset=${encodeURIComponent(a)}`);
      const NAME = {fifo: 'FIFO (oldest first)', lifo: 'LIFO (newest first)', pro_rata: 'Pro rata (haircut)'};
      const identity = r.contract ? '<p class="hint">Contract <code>' + esc(r.contract) + '</code>' +
        (r.token_id != null && r.token_id !== '' ? ' / Token ID ' + esc(String(r.token_id)) : '') + '</p>' : '';
      output.innerHTML = `<p class="hint">${esc(r.amount)} ${esc(r.asset)} sent ${esc(fmtTime(r.timestamp))}</p>` + identity +
        table(['Model', 'Source', 'Amount', 'Share'], Object.entries(r.models).flatMap(([m, parts]) => parts.map((x, i) => [i ? '' : esc(NAME[m] || m),
          x.source.startsWith('not covered') ? `<i>${esc(x.source)}</i>` : addrLink(p.network, x.source), esc(x.amount), esc(x.share_pct) + '%']))) +
        `<p class="hint">${esc(r.note)}</p>` + ((r.any_contact || []).length ? `<details><summary class="hint">Any contact: ${r.any_contact.length} sender${r.any_contact.length === 1 ? '' : 's'} had paid in before</summary>` +
          table(['Sender', 'Received before'], r.any_contact.slice(0, 50).map(x => [addrLink(p.network, x.source), esc(x.received_before) + ' ' + esc(r.asset)])) +
          `<p class="hint">${esc(r.any_contact_note)}</p></details>` : '') + (r.methodology ? `<p class="hint">Rules: ${esc(r.methodology)}</p>` : ''); }
    catch (err) { notify(err.message, 'error'); }
    finally { b.disabled = false; }
  });
  $('wRcBtn').addEventListener('click', async () => {
    const b = $('wRcBtn'), rcp = $('wRcAddr').value.trim();
    if (!rcp) return notify('Paste the address you are about to pay.', 'error');
    b.disabled = true;
    try { const r = await api(`/api/v1/intel/recipient-check/${encodeURIComponent(p.network)}/${encodeURIComponent(p.address)}?recipient=${encodeURIComponent(rcp)}`);
      $('wRcOut').innerHTML = `<p><span class="badge ${r.warnings.length ? 'b-bad' : ''}">${esc(r.verdict)}</span></p>` +
        r.warnings.map(w => `<div class="ind on"><b>${esc(w.severity)}</b> ${esc(w.text)}${w.resembles ? ' <span class="mono">' + w.resembles.map(esc).join(', ') + '</span>' : ''}</div>`).join('') +
        r.notes.map(n => `<p class="hint">${esc(n)}</p>`).join('') + `<p class="hint">${esc(r.note)}</p>`; }
    catch (err) { notify(err.message, 'error'); }
    finally { b.disabled = false; }
  });
  $('wTierSave').addEventListener('click', async () => {
    const b = $('wTierSave'); b.disabled = true;
    try { await api('/api/v1/intel/risk-tiers', {method: 'POST', body: JSON.stringify({network: p.network, address: p.address, tier: $('wTierSel').value, reason: $('wTierReason').value})});
      notify('Saved to your workspace risk-tier list. It applies to new lookups.', 'success'); }
    catch (err) { notify(err.message, 'error'); }
    finally { b.disabled = false; }
  });
  stablecoinFreezeFor(p.network, p.address);
  globalThis.freezeSimilarity?.show(p.network, p.address);
  if (typeof delegationFor === 'function') delegationFor(p.network, p.address);
  if (typeof portfolioFor === 'function') portfolioFor(p.network, p.address);
  // Balances & volumes
  $('wBalSource').textContent = bal.source ? `${bal.source} · ${bal.block != null ? 'block ' + bal.block + ' · ' : ''}${fmtTime(bal.retrieved_at)}` : '';
  if (bal.token_balances_note && !bal.error) setTimeout(() => $('wBalances').insertAdjacentHTML('beforeend', `<p class="hint">${esc(bal.token_balances_note)}</p>`), 0);
  if (typeof pendingCardFor === 'function') pendingCardFor(p.network, p.address);
  $('wBalances').innerHTML = bal.error ? `<div class="message error">${esc(bal.error)}</div>` :
    table(['Asset', 'Contract / issuer', 'Balance'], [[`<b>${esc(bal.asset)}</b>`, 'native', esc(bal.balance)]].concat((bal.tokens || []).map(t => [esc(t.asset), `<span class="mono">${esc(short(t.contract))}</span>`, esc(t.balance) + (t.decimals_known === false ? ' <span class="hint">(raw units)</span>' : '')])));
  const leftOut = globalThis.volumeExclusionsHtml?.(p);
  $('wVolumes').innerHTML = (leftOut ? '<p class="hint">' + leftOut + '</p>' : '') + balanceCheckHtml(p) +
    table(['Asset', 'Incoming', 'Outgoing', 'Net', 'In #', 'Out #'], p.volumes.map(v => [esc(v.asset) +
      (v.token_id != null && v.token_id !== '' ? ' <span class="mono" style="overflow-wrap:anywhere">#' + esc(String(v.token_id)) + '</span>' : '') +
      (v.contract ? `<br><small class="mono" title="${esc(v.contract)}">${esc(short(v.contract))}</small>` : ''), esc(v.incoming), esc(v.outgoing), esc(v.net ?? '—'), v.in_count, v.out_count]));
  // DeFi exposure
  const dx = p.defi_exposure || {protocols: []};
  $('wIncidents').innerHTML = incidentTable(p.network, p.incident_matches, 'No accepted incident reports match this wallet or its returned counterparties. Unverified and rejected submissions are never used.');
  const most = Math.max(0, ...dx.protocols.map(x => x.interactions));
  $('wDefi').innerHTML = (dx.protocols.length > 1 ? `<div class="ds-bars" style="margin-bottom:14px" role="img" aria-label="Transfers by protocol; the table lists the same">${dx.protocols.slice(0, 8).map(x =>
    `<div class="ds-bar"><span>${esc(x.protocol)}</span><div class="ds-bar-track"><div class="ds-bar-fill" style="width:${x.interactions / most * 100}%"></div></div><span class="ds-bar-value">${esc(x.interactions)}</span></div>`).join('')}</div>` : '') + (dx.protocols.length ? table(['Protocol', 'Interactions', 'In / Out', 'Assets', 'Contracts (source)'],
    dx.protocols.map(x => [esc(x.protocol), x.interactions, `${x.in_count} / ${x.out_count}`, esc(x.assets.join(', ')),
      x.contracts.map(k => `${addrLink(p.network, k.address)} ${esc(k.label || '')}` +
        (k.source_url ? ` <a class="link" href="${esc(k.source_url)}" target="_blank" rel="noopener">source</a>` : '')).join('<br>')]))
    : '<p class="hint">No transfers with labelled DeFi protocol contracts in this sample.</p>') +
    (dx.note ? `<p class="hint">${esc(dx.note)}</p>` : '');
  // Counterparties
  $('wCounterparties').innerHTML = table(['Counterparty', 'Interactions', 'In / Out', 'Assets', 'Sanctions', 'Labels', 'First / last', ''],
    p.counterparties.slice(0, 60).map(c => [addrLink(p.network, c.address), c.interactions, `${c.in_count} / ${c.out_count}`,
      '<span style="overflow-wrap:anywhere">' + esc(Object.entries(c.assets).map(([a, v]) => `${a}: +${v.in} / -${v.out}`).join('; ')) + '</span>' +
      (c.amounts_omitted ? '<small class="hint"> Missing asset identity for ' + esc(c.amounts_omitted) + ' transfer(s).</small>' : ''),
      `<span class="${sancClass(c.sanctions)}">${esc(c.sanctions || '—')}</span>`, esc((c.labels || []).map(l => l.label).join(', ') || (c.code ? '' : '—')) + ' ' + codeBadge(c.code),
      esc(fmtTime(c.first_seen)) + '<br>' + esc(fmtTime(c.last_seen)),
      `<button class="btn secondary sm" type="button" data-dossier="${esc(c.address)}">Dossier</button>`])) +
    '<div id="wDossier" class="mt" aria-live="polite"></div>' + (globalThis.walletTimeHtml ? globalThis.walletTimeHtml(p) : '');
  $('wCounterparties').onclick = async ev => {
    const btn = ev.target && ev.target.closest ? ev.target.closest('[data-dossier]') : null;
    if (!btn) return;
    btn.disabled = true;
    try { const d = await api(`/api/v1/intel/dossier/${encodeURIComponent(p.network)}/${encodeURIComponent(p.address)}?counterparty=${encodeURIComponent(btn.dataset.dossier)}`);
      const f = d.counterparty_facts;
      $('wDossier').innerHTML = `<h3 style="font-size:13px">Dossier: <span class="mono">${esc(d.counterparty)}</span></h3>` +
        `<p class="hint">${esc(d.transfers)} transfer(s) between ${esc(fmtTime(d.first_contact))} and ${esc(fmtTime(d.last_contact))}. ` +
        `Sanctions: ${esc(f.sanctions)}${f.workspace_tier ? ' · your tier: ' + esc(f.workspace_tier) : ''}` +
        `${f.entity_groups.length ? ' · groups: ' + f.entity_groups.map(g => esc(g.name)).join(', ') : ''}</p>` +
        (f.labels.length ? '<p class="hint">Labels: ' + f.labels.map(l => `${esc(l.label)} (${esc(l.classification)}, ${esc(l.source)})`).join('; ') + '</p>' : '') +
        table(['Direction', 'Asset', 'Transfers', 'Total'], d.totals.map(t => [esc(t.direction), esc(t.asset), t.transfers, esc(t.total)])) +
        table(['Time', 'Direction', 'Amount', 'Transaction'], d.timeline.map(t => [esc(fmtTime(t.timestamp)), esc(t.direction), esc(t.amount) + ' ' + esc(t.asset), txLink(p.network, t.tx_hash)])) +
        `<p class="hint">${esc(d.note)} Uses one wallet search.</p>`; }
    catch (err) { notify(err.message, 'error'); }
    finally { btn.disabled = false; }
  };
  // Behaviour
  const b = p.behaviour; $('wBehBadge').textContent = `${b.triggered_count} seen`; $('wBehBadge').className = 'badge';
  $('wBehaviour').innerHTML = `<p class="hint">Sample: ${b.sample_transfers} dated transfers · ${esc(b.period)} · ${esc(b.methodology_version)}</p>` + (b.ordinary_note ? `<p class="hint">${esc(b.ordinary_note)}</p>` : '') +
    b.indicators.map(i => `<details class="ind ${i.triggered ? 'on' : ''}" ${i.triggered ? 'open' : ''}><summary>${i.triggered ? '⚠ ' : i.unknown ? '? ' : '✓ '}${esc(i.title)} — ${esc(i.calculation)}</summary><p><b>Rule:</b> ${esc(i.rule)}</p><p><b>Period:</b> ${esc(i.time_period)}</p>${b.ordinary_percent?.[i.id] != null ? `<p><b>How common:</b> also seen on ${esc(b.ordinary_percent[i.id])} of 100 ordinary active ${esc(b.ordinary_network)} wallets.</p>` : ''}${i.evidence.length ? '<p><b>Evidence:</b> ' + i.evidence.slice(0, 8).map(ev => Object.entries(ev).map(([k, v]) => /tx/.test(k) ? `${esc(k)} ${txLink(p.network, v)}` : `${esc(k)} ${esc(short(v))}`).join(', ')).join(' | ') + '</p>' : ''}<p class="hint">${esc(i.limitations)}</p></details>`).join('');
  // S7.15: behavioural profile (context, not a score)
  const dp = p.behaviour_profile;
  if (dp && !dp.status) $('wBehaviour').insertAdjacentHTML('afterbegin', `<p class="hint"><b>Profile:</b> ${esc(dp.counterparties)} counterparties ` +
    `(top 3 = ${esc(Math.round(dp.top3_counterparty_share * 100))}% of transfers) · ${esc(dp.transfers_per_active_day)} transfers per active day · ` +
    `${dp.median_hours_before_next_out === null ? 'no in→out pairs' : 'funds typically leave after ' + esc(dp.median_hours_before_next_out) + ' h'} · ` +
    `${esc(Math.round(dp.night_share_utc_00_06 * 100))}% between 00:00 and 06:00 UTC${(dp.observations || []).length ? ' · ' + dp.observations.map(esc).join(' ') : ''} ` +
    `<span title="${esc(dp.note)}">(context only)</span></p>`);
  if (b.velocity?.length) $('wBehaviour').insertAdjacentHTML('beforeend', velocityHtml(b.velocity, p.network));
  // S3.18.02: timing workbench, per transfer or per transaction (grains kept apart), UTC
  globalThis.lastWalletProfile = p;
  if (p.timing && typeof timingHtml === 'function') $('wBehaviour').insertAdjacentHTML('beforeend', timingHtml(p.timing, 'transfer'));
  // Investigation assistant
  const ast = p.assistant || {findings: [], checked: [], notice: ''};
  $('wAsstBadge').textContent = `${ast.findings.length} ${ast.findings.length === 1 ? 'lead' : 'leads'}`; $('wAsstBadge').className = 'badge ' + (ast.findings.length ? 'b-warn' : 'b-ok');
  const confClass = c => c === 'High' ? 'b-bad' : c === 'Medium' ? 'b-warn' : 'b-ok';
  const engine = ast.engine && ast.engine.type === 'rules' ? 'Rules-based (not generative AI)' : '';
  $('wAssistant').innerHTML = `<p class="hint">${esc(ast.notice)} · ${esc(engine)} · ${esc(ast.methodology_version || '')}</p>` +
    (ast.status && ast.status !== 'ok' ? `<div class="message error">${esc(ast.status_note)}</div>` : '') +
    (ast.findings.length ? ast.findings.map((f, index) => `<details class="ind on"><summary>${esc(f.title)} <span class="badge ${confClass(f.confidence)}">${esc(f.confidence)} confidence</span></summary>` +
      `<p><b>Why flagged:</b> ${esc(f.why)}</p><p><b>Rule:</b> ${esc(f.rule)}</p><p><b>Confidence basis:</b> ${esc(f.confidence_basis)}</p>` +
      `<p><b>Supporting transactions:</b> ${f.supporting_transactions.map(h => txLink(p.network, h)).join(', ') || '—'}</p>` +
      (f.provenance ? `<p class="hint"><b>Evidence:</b> ${esc((f.evidence_ids || []).join(', '))} · ${esc(f.provenance.network)} · ` +
        `${esc(f.provenance.sources.join(', '))} · retrieved ${esc(fmtTime(f.provenance.retrieved_at))} · ` +
        `${esc(f.provenance.coverage.transfers_analysed)} transfers analysed${f.provenance.coverage.complete_history ? ' (full history)' : ' (partial history)'}</p>` : '') +
      `<p><b>Alternative explanations:</b> ${esc(f.alternative_explanations.join(' '))}</p>` +
      (f.data_gaps.length ? `<p><b>Data gaps:</b> ${esc(f.data_gaps.join(' '))}</p>` : '') +
      (f.evidence_ids?.length ? `<p><button class="btn secondary" type="button" data-save-assistant="${index}">Add finding to case</button></p>` : '') +
      `<details><summary class="hint">Evidence (${f.evidence.length})</summary><pre class="message" style="max-height:220px;overflow:auto">${esc(JSON.stringify(f.evidence, null, 2))}</pre></details></details>`).join('')
      : '<div class="empty">No leads in the retrieved sample.</div>') +
    ((ast.withheld || []).length ? `<p class="hint">Withheld (no supporting data): ${esc(ast.withheld.map(w => w.title).join(', '))}</p>` : '') +
    `<p class="hint">Checks run: ${esc(ast.checked.map(c => String(c).replace(/_/g, ' ')).join(', '))}</p>`;
  if (typeof resetBalanceVolume === 'function') resetBalanceVolume();
  if ($('wApprovalsOut')) $('wApprovalsOut').textContent = 'Press Check approvals (EVM networks only).';
  if ($('wClusterOut')) $('wClusterOut').textContent = 'Press Find related wallets (UTXO and EVM networks).';
  // Labels & coverage
  $('wLabels').innerHTML = window.AMLProLabelEvidence
    ? window.AMLProLabelEvidence.render(p.labels)
    : (p.labels.length ? table(['Label', 'Classification', 'Source', 'Confidence'], p.labels.map(l => [esc(l.label), esc(l.classification), l.source_url ? `<a class="link" href="${esc(l.source_url)}" target="_blank" rel="noopener">${esc(l.source)}</a>` : esc(l.source), esc(l.confidence)])) : '<p class="hint">No labels. Absence of a label is not evidence of low risk.</p>');
  $('wLabels').insertAdjacentHTML('afterbegin', contractTypeHtml(p.contract_type));
  const freshness = p.data_freshness || {};
  const retrievalRows = (freshness.source_retrievals || []).map(x => [
    esc(x.data_kind || '—'),
    x.source_url ? `<a class="link" href="${esc(x.source_url)}" target="_blank" rel="noopener">${esc(x.source || x.source_url)}</a>` : esc(x.source || '—'),
    esc(fmtTime(x.retrieved_at)) + (x.from_cache ? ` <small class="hint">kept answer, ${esc(x.from_cache.oldest_seconds)} s old when this was opened</small>` : '')
  ]);
  const historyState = cov.history_error ? 'retrieval error'
    : cov.more_available || cov.next_cursor || cov.complete_history === false ? 'partial'
    : cov.complete_history === true ? 'provider-reported complete' : 'completeness unknown';
  $('wCoverage').innerHTML = `<p><b>Initial history:</b> ${historyState} · ${cov.pages_fetched} page(s) · ${cov.transfers} transfers${cov.more_available ? ' · more available' : ''}</p>` +
    (cov.history_error ? `<div class="message error">${esc(cov.history_error)}</div>` : '') + `<p class="hint">${esc(cov.coverage_note)}</p>` + (globalThis.AMLProHistoryCoverage?.renderLists(cov.lists) || '') +
    `<p><b>Report assembled:</b> ${esc(fmtTime(freshness.assembled_at || p.generated_at))}</p>` +
    `<p><b>Latest provider retrieval:</b> ${esc(fmtTime(freshness.retrieved_at))} · Cache TTL: ${esc(freshness.cache_ttl_seconds ?? '—')}s</p>` +
    table(['Data', 'Provider / source', 'Retrieved at'], retrievalRows) +
    table(['Source', 'Type', 'Notes'], p.sources.map(x => [x.url ? `<a class="link" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a>` : esc(x.name), esc(x.type), esc(x.notes)])) +
    p.limitations.map(l => `<p class="hint">• ${esc(l)}</p>`).join('');
  const assets = [...new Set(W.rows.map(t => t.asset))];
  $('fAsset').innerHTML = '<option value="">All assets</option>' + assets.map(a => `<option>${esc(a)}</option>`).join('');
  $('wMore').disabled = !W.cursor; renderTxRows();
}
const SPAM_FLAGS = {zero_value: 'Zero-value transfer (common in address-poisoning spam)', lookalike_address: 'Counterparty imitates another counterparty address (possible address poisoning)', lookalike_token: 'Token symbol uses hidden or look-alike characters (possible fake token)', dust_token: 'Incoming token dust below 0.000001 (common in spam-token airdrops)', unlisted_token_contract: 'Token uses the symbol of an issuer-listed asset on this network but comes from a different contract (possible impostor token)', advert_token: 'Incoming token whose name is a web address or an offer (common in spam airdrops)'};
// S2.16.03: the provider gave no usable decimals, so the amount cannot be shown in whole tokens.
function amountCell(t) { return (t.data_quality || []).includes('decimals_unknown') && t.amount == null ? 'unknown decimals (' + (t.raw_amount ?? '?') + ' base units)' : t.amount; }
function tokenIdText(value) {
  if (typeof value === 'string') return value.trim();
  return Number.isSafeInteger(value) && value >= 0 ? String(value) : '';
}
function filteredRows() {
  const d = $('fDir').value, a = $('fAsset').value, hideSpam = $('fSpam').checked, f = $('fFrom').value, to = $('fTo').value, min = parseFloat($('fMin').value), query = $('fText').value.trim();
  const q = query.startsWith('#') ? query : query.toLowerCase();
  return W.rows.filter(t => (!hideSpam || !(t.flags || []).length) && (!d || t.direction === d) && (!a || t.asset === a) && (!f || (t.timestamp || '') >= f) && (!to || (t.timestamp || '').slice(0, 10) <= to) &&
    (isNaN(min) || parseFloat(t.amount) >= min) && (!q || (q.startsWith('#')
      ? q.length > 1 && tokenIdText(t.token_id) === q.slice(1)
      : [t.tx_hash, t.from_address, t.to_address, tokenIdText(t.token_id), t.token_standard].some(x => String(x ?? '').toLowerCase().includes(q)))));
}
function nftIdentityLabel(transfer) {
  const item = transfer && typeof transfer === 'object' ? transfer : {};
  const rawId = tokenIdText(item.token_id);
  const standard = item.token_standard === 'ERC-721' || item.token_standard === 'ERC-1155' ? item.token_standard : null;
  const kind = item.kind === 'nft' ? 'NFT' : item.kind === 'multi_token' ? 'Multi-token' : null;
  if (!rawId) return kind ? kind + ' token ID unavailable' : '—';
  return standard ? standard + ' #' + String(rawId) : (kind ? kind + ' token ID #' : 'Token ID #') + String(rawId);
}
function renderTxRows() {
  const rows = filteredRows(), pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  W.page = Math.min(W.page, pages - 1); const net = W.profile.network;
  const slice = rows.slice(W.page * PAGE_SIZE, (W.page + 1) * PAGE_SIZE);
  $('wTxRows').innerHTML = slice.length ? slice.map((t, i) => {
    const cp = t.direction === 'out' ? t.to_address : t.from_address;
    return `<tr><td>${esc(fmtTime(t.timestamp))}</td><td>${esc(t.direction || '—')}</td><td>${addrLink(net, cp)}</td><td>${esc(t.asset)}</td><td>${esc(amountCell(t))}</td><td>${esc(nftIdentityLabel(t))}</td><td>${esc(t.status || '—')}${(t.flags || []).length ? ` <span class="badge warn" title="${esc(t.flags.map(f => SPAM_FLAGS[f] || f).join('; '))}">possible spam</span>` : ''}${t.block_unconfirmed ? ' <span class="badge b-warn" title="The source lists this transaction with two different blocks or times. It may be counted twice.">block not confirmed</span>' : ''}</td><td>${txLink(net, t.tx_hash)}</td><td><button class="btn secondary" type="button" data-addtx="${esc(t.tx_hash)}">+ Case</button></td></tr>`;
  }).join('') : '<tr><td colspan="9" class="empty">No transfers match the filters.</td></tr>';
  $('wPageInfo').textContent = `${rows.length} of ${W.rows.length} transfers · page ${W.page + 1}/${pages}`;
  const byId = $('fText').value.trim().startsWith('#');
  const filterNote = byId ? (rows.length ? 'Token ID #' + tokenIdText(rows[0].token_id) + ' \u00b7 ' : 'No token ID matches \u00b7 ') : '';
  $('wTxCaption').textContent = filterNote + (W.cursor ? 'More history is available from the source' : 'Showing retrieved history');
}
['fDir', 'fAsset', 'fFrom', 'fTo', 'fMin', 'fText', 'fSpam'].forEach(id => $(id).addEventListener('input', () => { W.page = 0; renderTxRows(); }));
$('wPrev').addEventListener('click', () => { W.page = Math.max(0, W.page - 1); renderTxRows(); });
$('wNext').addEventListener('click', () => { W.page += 1; renderTxRows(); });
$('wTxRows').addEventListener('click', e => { const b = e.target.closest('[data-addtx]'); if (b) addReferenceToCase('transaction_hash', W.profile.network + ' transaction', b.dataset.addtx, 'From wallet investigation of ' + W.profile.address); });
$('wMore').addEventListener('click', async () => {
  const wallet = W, cursor = wallet.cursor, button = $('wMore');
  if (!cursor || button.disabled) return;
  button.disabled = true;
  try {
    const d = await api(`/api/v1/chains/${wallet.profile.network}/address/${encodeURIComponent(wallet.profile.address)}/history?limit=50&cursor=${encodeURIComponent(cursor)}`);
    if (wallet !== W || wallet.cursor !== cursor) return;
    if (!Array.isArray(d?.items) || d.items.some(item => !item || typeof item !== 'object' || Array.isArray(item))) {
      notify('Invalid history page. The previous transfers were retained.', 'error');
      return;
    }
    const next = d.next_cursor;
    const invalid = next != null && (typeof next !== 'string' || !next.trim() || next === cursor);
    if (window.AMLProHistoryCoverage) window.AMLProHistoryCoverage.attachPage($('wCoverage'), d);
    wallet.rows = wallet.rows.concat(d.items);
    wallet.cursor = invalid ? null : next;
    renderTxRows();
    if (invalid) notify('History pagination stopped because the continuation cursor was invalid or repeated. Coverage remains uncertain.', 'error');
    else notify(`Loaded ${d.items.length} more transfers`, 'success');
  } catch (e) {
    if (wallet === W) notify(e.message, 'error');
  } finally {
    if (wallet === W) button.disabled = !wallet.cursor;
  }
});
$('wWatch').addEventListener('click', () => addToWatch(W.profile.network, W.profile.address, 'watch'));
// S2.16.02: share of the address history actually read, against the provider's own total.
function completenessText(r) {
  const base = `${r.transactions_read} transaction(s) read in ${r.pages_read} page(s)`;
  if (r.status === 'COMPLETE') return `History complete: ${base}` + (r.provider_reported_transactions !== null ? ` (provider reports ${r.provider_reported_transactions}).` : '; the provider has no further page.');
  if (r.status === 'PARTIAL') return `History partial: ${base} of ${r.provider_reported_transactions} reported by the provider (${r.percent_read}%).`;
  if (r.status === 'INCONSISTENT') return `Sources disagree: ${base}, more than the ${r.provider_reported_transactions} the provider reports.`;
  return `Coverage unverified: ${base}; more pages exist and the provider reports no total.` + (r.history_error ? ' ' + r.history_error : '');
}
$('wCompleteness').addEventListener('click', async () => {
  const b = $('wCompleteness'); b.disabled = true;
  try { const r = await api(`/api/v1/intel/completeness/${encodeURIComponent(W.profile.network)}/${encodeURIComponent(W.profile.address)}`);
    notify(completenessText(r), r.status === 'COMPLETE' ? 'success' : 'error'); }
  catch (err) { notify(err.message, 'error'); }
  finally { b.disabled = false; }
});
// S10.11: corroboration of stored intelligence for this address.
function fusionText(r) {
  if (!r.categories.length) return 'AMLPro holds no labels or list entries for this address. That does not mean it is safe.';
  return r.categories.map(c => `${c.category}: ${c.independent_sources} independent source(s) (${c.corroboration})`).join(' · ') +
    (r.conflict ? ` · Conflict: ${r.conflict.benign.join(', ')} vs ${r.conflict.illicit.join(', ')}.` : '') + ' Corroboration is not proof.';
}
$('wFusion').addEventListener('click', async () => {
  const b = $('wFusion'); b.disabled = true;
  try { const r = await api(`/api/v1/intel/fusion/${encodeURIComponent(W.profile.network)}/${encodeURIComponent(W.profile.address)}`);
    notify(fusionText(r), r.conflict ? 'error' : 'success'); }
  catch (err) { notify(err.message, 'error'); }
  finally { b.disabled = false; }
});
// S2.16.01: do two independent history sources agree on this wallet's newest page?
function agreementText(r) {
  const extra = ((r.amount_not_comparable || []).length ? ` ${r.amount_not_comparable.length} could not be compared because a source gave no amount.` : '') +
    ((r.sources_not_used || []).length ? ` Not used: ${r.sources_not_used.map(x => x.host).join(', ')} (refused).` : '');
  if (r.status === 'AGREE') return `Sources agree: ${r.common} transfer(s) match between ${r.source_a.host} and ${r.source_b.host} since ${r.window_from || 'the start of both pages'}.` + extra;
  if (r.status === 'DISAGREE') return `Sources disagree (${r.source_a.host} vs ${r.source_b.host}): ${r.only_in_a.length} only in the first, ` +
    `${r.only_in_b.length} only in the second, ${r.amount_mismatch.length} with different amounts. Neither source is presumed right.` + extra;
  return r.note || r.status;
}
$('wCompare').addEventListener('click', async () => {
  const b = $('wCompare'); b.disabled = true;
  try { const r = await api(`/api/v1/intel/provider-agreement/${encodeURIComponent(W.profile.network)}/${encodeURIComponent(W.profile.address)}`);
    notify(agreementText(r), r.status === 'AGREE' ? 'success' : r.status === 'DISAGREE' || r.status === 'UNAVAILABLE' ? 'error' : 'info'); }
  catch (err) { notify(err.message, 'error'); }
  finally { b.disabled = false; }
});
$('wBookmark').addEventListener('click', () => addToWatch(W.profile.network, W.profile.address, 'bookmark'));
$('wAssistant').addEventListener('click', async event => {
  const button = event.target.closest('[data-save-assistant]');
  if (!button || button.disabled) return;
  const caseId = selectedCaseId;
  if (!caseId) return notify('Open a case before adding a finding.', 'error');
  const assistant = W.profile?.assistant;
  const finding = assistant?.findings[Number(button.dataset.saveAssistant)];
  if (!finding?.evidence_ids?.length || !finding.provenance) return;
  const records = new Map((assistant.evidence || []).map(record => [record.id, record]));
  if (finding.evidence_ids.some(id => !records.has(id))) return notify('The evidence register is incomplete.', 'error');

  const coverage = finding.provenance.coverage || {};
  const body = [
    finding.title,
    `Rules-based lead · ${assistant.methodology_version || 'methodology unverified'} · ${finding.provenance.network}`,
    finding.why,
    `Rule: ${finding.rule}`,
    `Confidence: ${finding.confidence} · ${finding.confidence_basis}`,
    `Coverage: ${coverage.transfers_analysed ?? 'unknown'} transfers · ${coverage.complete_history === true ? 'full history' : 'partial or unverified history'}`,
    ...finding.evidence_ids.map(id => {
      const record = records.get(id);
      return `${id} · ${record.tx_hash} · ${record.source || 'source unverified'} · retrieved ${record.retrieved_at || 'time unverified'}`;
    }),
    ...((finding.data_gaps || []).map(gap => `Data gap: ${gap}`)),
    ...((finding.alternative_explanations || []).map(reason => `Alternative: ${reason}`)),
    assistant.notice,
  ].filter(Boolean).join('\n');
  if (body.length > 10000) return notify('The finding exceeds the case note limit. Preserve the full evidence in a separate attachment.', 'error');
  button.disabled = true;
  try {
    await api(`/api/v1/cases/${encodeURIComponent(caseId)}/findings`, {
      method: 'POST', body: JSON.stringify({kind: 'automated', body})
    });
    notify('Automated finding added to case', 'success');
    if (selectedCaseId === caseId) await openCase(caseId);
  } catch (error) {
    notify(error.message, 'error');
  } finally {
    button.disabled = false;
  }
});
$('wCase').addEventListener('click', () => addReferenceToCase('wallet_address', W.profile.network + ' wallet', W.profile.address,
  `Risk ${W.profile.risk.band}; sanctions ${W.profile.sanctions.classification}; retrieved ${W.profile.generated_at}`));
$('wNewCase').addEventListener('click', () => { $('caseAddress').value = W.profile.address; $('caseNetwork').value = W.profile.network;
  $('caseTitle').value = 'Wallet investigation ' + short(W.profile.address); location.hash = '#cases'; setTimeout(() => $('caseTitle').focus(), 50); });
$('wCanvas').addEventListener('click', () => W.profile && openCanvas(W.profile.network, W.profile.address, {focusIfPresent: true}));
$('gCanvas').addEventListener('click', () => G.seed && openCanvasFromTrace(G.network, G.seed, G.edges));
$('wTrace').addEventListener('click', () => { $('trNetwork').value = W.profile.network; $('trSeed').value = W.profile.address; location.hash = '#graph'; });
$('wSave').addEventListener('click', async () => {
  const title = prompt('Investigation title', `${W.profile.network_name} ${short(W.profile.address)}`); if (!title) return;
  try { const r = await api('/api/v1/workspace/investigations', {method: 'POST', body: JSON.stringify({title, network: W.profile.network, address: W.profile.address, snapshot: W.profile})});
    notify('Saved as ' + r.id, 'success'); } catch (e) { notify(e.message, 'error'); }
});
$('wPdf').addEventListener('click', async () => {
  $('wPdf').disabled = true; $('wPdf').textContent = 'Building…';
  try { const h = await downloadPost('/api/v1/intel/reports/wallet', {network: W.profile.network, address: W.profile.address, pages: Number($('walletPages').value), include_trace: confirm('Include a 2-hop fund-flow trace in the report?')}, 'amlpro-report.pdf');
    notify('Report ' + h.get('X-Report-Reference') + ' · evidence SHA-256 ' + h.get('X-Evidence-SHA256'), 'success'); }
  catch (e) { notify(e.message, 'error'); } finally { $('wPdf').disabled = false; $('wPdf').textContent = 'PDF report'; }
});
$('wCsv').addEventListener('click', () => downloadGet(`/api/v1/intel/wallet/${W.profile.network}/${encodeURIComponent(W.profile.address)}/transfers.csv?pages=${$('walletPages').value}`, 'amlpro-transfers.csv').catch(e => notify(e.message, 'error')));
// Dataset policy (Central Intelligence): unverified MBAL labels and research observations never leave AMLPro in exports.
function exportableProfile(p) {
  const {mbal_labels, research_observation, ...rest} = p || {};
  return {...rest, labels: (rest.labels || []).filter(l => !String(l.source || '').startsWith('BitcoinHeist')),
    export_note: 'Datasets whose licence does not allow redistribution (MBAL, BitcoinHeist) are left out of this file.'};
}
$('wJson').addEventListener('click', () => download(`amlpro-${W.profile.network}-${short(W.profile.address)}.json`, JSON.stringify(exportableProfile(W.profile), null, 2), 'application/json', 'wallet_snapshot'));
$('wLabelForm').addEventListener('submit', async e => {
  e.preventDefault();
  try { await api('/api/v1/labels', {method: 'POST', body: JSON.stringify({network: W.profile.network, address: W.profile.address, label: $('wLabelText').value})});
    $('wLabelText').value = ''; const l = await api(`/api/v1/labels/${W.profile.network}/${encodeURIComponent(W.profile.address)}`); W.profile.labels = l.labels; renderWallet(W.profile); notify('Note added', 'success'); }
  catch (err) { notify(err.message, 'error'); }
});
async function addToWatch(network, address, kind) {
  try { const r = await api('/api/v1/workspace/watchlist', {method: 'POST', body: JSON.stringify({network, address, kind})});
    notify(`${kind === 'watch' ? 'Watching' : 'Bookmarked'} · screening: ${r.last_result}`, r.alert ? 'error' : 'success'); }
  catch (e) { notify(e.message, 'error'); }
}

// ------------------------------------------------------------------ transaction investigation
let TX = null;
// Plain-language summary uses only returned transaction fields and an optional receipt decoder result.
function transactionSummary(tx, decoded = null) {
  const clean = (value, max = 120) => String(value == null || value === '' ? 'unavailable' : value).replace(/\s+/g, ' ').slice(0, max);
  const records = values => Array.isArray(values)
    ? values.filter(item => item && typeof item === 'object' && !Array.isArray(item)) : [];
  const transfers = records(tx?.transfers);
  const parts = [];
  parts.push('Provider-reported status: ' + clean(tx && tx.status) + '.');
  if (Array.isArray(tx?.transfers) && transfers.length !== tx.transfers.length) {
    parts.push('Malformed transfer entries were omitted.');
  }
  if (transfers.length) {
    const shown = transfers.slice(0, 5).map(t =>
      clean(t.from_address, 48) + ' → ' + clean(t.to_address, 48) + ': ' +
      clean(t.amount, 48) + ' ' + clean(t.asset, 32) + ' (' + clean(t.kind, 32) + ')');
    parts.push('Normalized transfer records (' + transfers.length + '): ' + shown.join('; ') +
      (transfers.length > shown.length ? '; ' + (transfers.length - shown.length) + ' more not listed.' : '.'));
    if (transfers.length > shown.length) {
      // S4.6.01: many transfers. Exact decimal totals per asset and contract; NFTs are counted, never summed.
      const addDecimal = (a, b) => {
        const [ai, af = ''] = a.split('.'), [bi, bf = ''] = b.split('.'), width = Math.max(af.length, bf.length);
        const sum = (BigInt(ai + af.padEnd(width, '0')) + BigInt(bi + bf.padEnd(width, '0'))).toString().padStart(width + 1, '0');
        const whole = sum.slice(0, sum.length - width), frac = sum.slice(sum.length - width).replace(/0+$/, '');
        return frac ? whole + '.' + frac : whole;
      };
      const party = v => typeof v === 'string' && v.trim() ? v.trim().toLowerCase() : null;
      const senders = new Set(transfers.map(t => party(t.from_address)).filter(Boolean));
      const receivers = new Set(transfers.map(t => party(t.to_address)).filter(Boolean));
      const groups = new Map();
      for (const t of transfers) {
        const nft = t.kind === 'nft' || t.kind === 'multi_token';
        const key = (nft ? 'nft|' : 'ft|') + clean(t.asset, 32) + '|' + String(t.contract || '').toLowerCase();
        const g = groups.get(key) || {asset: clean(t.asset, 32), contract: String(t.contract || ''), nft, count: 0, total: '0', unknown: 0};
        g.count += 1;
        const amount = typeof t.amount === 'number' && Number.isFinite(t.amount) && t.amount >= 0 ? String(t.amount) : t.amount;
        if (!nft && typeof amount === 'string' && /^\d+(\.\d+)?$/.test(amount.trim())) g.total = addDecimal(g.total, amount.trim());
        else if (!nft) g.unknown += 1;
        groups.set(key, g);
      }
      const symbols = [...groups.values()].reduce((m, g) => m.set(g.asset, (m.get(g.asset) || 0) + 1), new Map());
      const label = g => g.asset + (symbols.get(g.asset) > 1 && g.contract ? ' (contract ' + clean(g.contract, 12) + '…)' : '');
      const lines = [...groups.values()].sort((a, b) => b.count - a.count).map(g => g.nft
        ? g.count + ' NFT or multi-token transfer(s) of ' + label(g)
        : g.total + ' ' + label(g) + ' in ' + g.count + ' transfer(s)' + (g.unknown ? ', ' + g.unknown + ' without a readable amount' : ''));
      parts.push('Across all ' + transfers.length + ' listed records: ' + senders.size + ' sender(s), ' + receivers.size + ' receiver(s); ' +
        lines.slice(0, 6).join('; ') + (lines.length > 6 ? '; ' + (lines.length - 6) + ' more asset(s).' : '.') +
        ' Totals add listed records only and are not netted between parties.');
    }
    if (tx.transfers_truncated === true) {
      parts.push('The source returned only part of the transfers of this transaction; counts and totals cover the listed records only.');
    }
  } else {
    parts.push('No transfer records were returned; this does not establish that no value moved.');
  }
  if (decoded && typeof decoded === 'object') {
    const events = records(decoded.events);
    const validCount = n => Number.isSafeInteger(n) && n >= 0;
    const count = validCount(decoded.decoded_count) ? decoded.decoded_count : null;
    const logs = validCount(decoded.log_count) ? decoded.log_count : null;
    if (count == null || count < events.length) {
      parts.push('Receipt decoder count unavailable or inconsistent.');
    } else {
      parts.push('Receipt decoder result: ' + count + ' catalogued event(s)' +
        (logs == null ? '.' : ' from ' + logs + ' log(s).'));
    }
    if (Array.isArray(decoded.events) && events.length !== decoded.events.length) {
      parts.push('Malformed event entries were omitted.');
    }
    if (events.length) {
      parts.push('Decoded event details: ' + events.slice(0, 5).map(e =>
        clean(e.action, 48) + ' (' + clean(e.event, 80) + '; attribution ' +
        clean(e.attribution && e.attribution.level, 40) + ')').join('; ') +
        (events.length > 5 ? '; ' + (events.length - 5) + ' more not listed.' : '.'));
    } else if (count === 0 && !decoded.truncated && decoded.events?.length === 0 && Array.isArray(decoded.events)) {
      parts.push('No catalogued DeFi event was decoded; this does not mean no DeFi interaction occurred.');
    } else {
      parts.push('Decoded event details are unavailable.');
    }
    if (decoded.truncated) parts.push('The decoder reports truncated results.');
  } else {
    parts.push('Receipt event decoding has not been requested or is unavailable; no event detail is inferred.');
  }
  parts.push('Generated from observed response fields. This summary does not establish intent, ownership, or complete activity.');
  return parts.join(' ');
}
function renderTxSummary(tx, decoded = null) {
  const target = $('txSummary');
  if (target) target.textContent = transactionSummary(tx, decoded);
}

$('txForm').addEventListener('submit', e => { e.preventDefault(); investigateTx($('txNetwork').value, $('txHash').value.trim()); });
function renderTransactionAssistant(assistant) {
  const findings = assistant?.findings || [], evidence = new Map((assistant?.evidence || []).map(item => [item.id, item]));
  $('txAssistant').innerHTML = '<div class="sectionhead"><div><h2>Evidence-grounded transaction summary</h2>' +
    '<small>Deterministic summary of provider-returned fields; it does not infer ownership, intent, guilt or risk.</small></div></div>' +
    (findings.length ? findings.map(f => `<div class="message"><b>${esc(f.title)}</b><p>${esc(f.statement)}</p>` +
      `<small>Evidence: ${(f.evidence_ids || []).map(id => { const item = evidence.get(id); return item ? `${esc(id)} · ${esc(item.source)} · ${esc(item.network)} · ${esc(item.tx_hash)}` : esc(id); }).join('<br>')}</small></div>`).join('') :
      '<p class="hint">No transaction explanation is available because the provider response did not contain sufficient network and transaction evidence.</p>') +
    (assistant?.data_gaps || []).map(gap => `<p class="hint">Data limitation: ${esc(gap)}</p>`).join('');
}
// The plain fields of the record, so it can be compared with an explorer line by line (S4.1).
function txFieldsHtml(d) {
  if (!d) return '';
  const rows = [['Nonce', d.nonce], ['Transaction type', d.type], ['Position in block', d.position], ['Gas limit', d.gas_limit], ['Gas used', d.gas_used], ['Input data', d.input_bytes == null ? null : d.input_bytes + ' bytes'],
    ['Event logs', d.log_count], ['Block hash', d.block_hash]];
  return '<details style="grid-column:1/-1"><summary class="hint">Technical fields</summary><div class="kv">' + rows.map(([k, v]) => `<div><small>${esc(k)}</small><b style="overflow-wrap:anywhere">${esc(v ?? 'not given by the source')}</b></div>`).join('') + '</div></details>';
}
function feeCheckHtml(f) {
  if (!f) return '';
  const word = {matches: 'Fee checked', different: 'The fee does not add up', impossible: 'This record cannot be right', not_checked: 'Fee not checked'}[f.state];
  return `<div style="grid-column:1/-1"><small>${esc(word)}</small><b>${['different', 'impossible'].includes(f.state) ? '<span class="badge b-bad">Check this</span> ' : ''}${esc(f.detail)}</b></div>`;
}
async function investigateTx(network, hash) {
  location.hash = '#transaction'; $('txNetwork').value = network; $('txHash').value = hash;
  if (typeof txReplaceClear === 'function') txReplaceClear();
  $('txLookup').disabled = true; msg($('txMessage'), `Retrieving transaction from ${netName(network)}…`, '');
  try {
    const t = await api(`/api/v1/intel/tx/${encodeURIComponent(network)}/${encodeURIComponent(hash)}`); TX = t;
    $('txContractOutput').textContent = '';
    $('txContractBtn').disabled = false;
    $('txForensicsOutput').textContent = ''; $('txForensicsOutput').classList.add('hidden');
    $('txForensicsBtn').disabled = false; $('txAbiBtn').classList.add('hidden');
    const nft = (t.transfers || []).find(x => x.token_standard === 'ERC-721');
    $('txNftContract').value = nft?.contract || ''; $('txNftId').value = nft?.token_id || '';
    $('txNftOutput').textContent = ''; $('txNftOutput').classList.add('hidden');
    $('txHoldersOutput').textContent = ''; $('txHoldersOutput').classList.add('hidden');
    $('txPreview').textContent = ''; $('txPreview').classList.add('hidden');
    $('txExecutionBtn').classList.toggle('hidden', NET_BY[network]?.family !== 'EVM');
    $('txDefiBtn').disabled = false;
    $('txDefiBtn').textContent = 'Decode DeFi events';
    $('txDefiBtn').classList.toggle('hidden', NET_BY[network]?.family !== 'EVM');
    $('txBalBtn').classList.toggle('hidden', NET_BY[network]?.family !== 'EVM');
    $('txMevBtn').classList.toggle('hidden', NET_BY[network]?.family !== 'EVM');
    $('txMev').innerHTML = '<p class="hint">Compares this swap with the transactions just before and after it in the same block.</p>';
    $('txBal').innerHTML = '<p class="hint">Per-address token and native-coin changes computed from the receipt. Works on any standard RPC.</p>';
    $('txDefi').innerHTML = '<p class="hint">Decodes standard DeFi events from the transaction receipt. Protocols are named only for official or factory-verified contracts.</p>';
    $('txExecution').innerHTML = '<p class="hint">Optional provider-backed call tracing. Requires debug_traceTransaction support on the configured RPC.</p>';
    $('txResult').classList.remove('hidden'); $('txMessage').classList.add('hidden'); $('txId').textContent = t.tx_hash;
    if (t.fallback_reason) msg($('txMessage'), `Data source note: ${t.fallback_reason}`, t.receipt_unavailable ? 'error' : '');
    $('txRiskBadge').className = txRiskClass(t.risk); $('txRiskBadge').textContent = t.risk.headline || 'Risk: ' + t.risk.band;
    $('txChecks').innerHTML = txRiskHtml(network, t.risk);
    const kv = [['Network', netName(network)], ['Status', t.status || '—'], ['Block / ledger', t.block ?? '—'], ['Time', fmtTime(t.timestamp)],
      ['Fee', t.fee ? `${t.fee} ${t.fee_asset}` : '—'], ['Transfers', t.transfers.length], ['Contract interaction', t.contract_interaction ? 'Yes' + (t.method_id ? ` (${t.method_id})` : '') : (t.contract_types || []).join(', ') || 'No'],
      ['Source', t.source]];
    $('txKv').innerHTML = kv.map(([k, v]) => `<div><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('') +
      (t.attempted_transfer ? `<div style="grid-column:1/-1"><small>Attempted, not moved</small><b>${esc(t.attempted_transfer.amount)} ${esc(t.attempted_transfer.asset)} to ${addrLink(network, t.attempted_transfer.to_address)}. The transaction failed, so nothing arrived.</b></div>` : '') + txFieldsHtml(t.details) + feeCheckHtml(t.fee_check) +
      (t.status_note ? `<div style="grid-column:1/-1"><small>Result not recorded</small><b>${esc(t.status_note)}</b></div>` : '') +
      (t.privacy_note ? `<div style="grid-column:1/-1"><small>Privacy</small><b>${esc(t.privacy_note)}</b></div>` : '');
    $('txTransfers').innerHTML = table(['From', 'To', 'Asset', 'Amount', 'Type', 'Place in transaction', 'Token standard / ID'], t.transfers.map(x => [addrLink(network, x.from_address), addrLink(network, x.to_address), esc(x.asset), `<span${x.raw_amount ? ` title="${esc(x.raw_amount)} base units, ${esc(x.decimals ?? 'unknown')} decimals"` : ''}>${esc(amountCell(x))}</span>`, esc(x.kind), esc(x.position || '—'), esc(nftIdentityLabel(x))])) +
      (t.inputs ? '<p class="hint">UTXO inputs: ' + t.inputs.map(i => esc(short(i.address)) + ' ' + esc(i.amount)).join(', ') + '</p>' : '');
    if (typeof loadTxUsd === 'function') loadTxUsd(network, t.tx_hash);
    if (typeof smartTxFor === 'function') smartTxFor(network, t.tx_hash);
    $('txParties').innerHTML = table(['Address', 'Sanctions', 'Labels'], t.parties.map(p => [addrLink(network, p.address, p.address), `<span class="${sancClass(p.sanctions)}">${esc(p.sanctions)}</span>`, esc(p.labels.map(l => l.label).join(', ') || (p.code ? '' : '—')) + ' ' + codeBadge(p.code)]));
    $('txParties').insertAdjacentHTML('beforeend', '<h3 style="font-size:12px;margin-top:12px">Reviewed incident reports</h3>' + incidentTable(network, t.incident_matches, 'No accepted incident reports match this transaction or its parties.'));
    renderTxSummary(t);
    renderTransactionAssistant(t.assistant);
    const vis = t.visibility;
    if (vis && vis.limits.length) $('txAssistant').insertAdjacentHTML('beforeend', '<div class="message"><b>What this transaction does not show</b>' +
      vis.limits.map(l => `<p>${esc(l.text)}${l.addresses ? ' ' + l.addresses.map(a => txAddr(a)).join(', ') : ''}</p>`).join('') + `<p class="hint">${esc(vis.note)}</p></div>`);
    const ts = t.token_safety;
    if (ts && ts.warnings.length) $('txAssistant').insertAdjacentHTML('afterbegin', '<div class="notice"><b>Possible fake token</b>' +
      ts.warnings.map(w => `<p>${esc(w.text)} <span class="mono">${esc(w.contract || '')}</span>${w.transfers > 1 ? ` (in ${Number(w.transfers)} transfers)` : ''}${w.issuer_listed && w.issuer_listed.length ? ' · issuer lists: <span class="mono">' + w.issuer_listed.map(esc).join(', ') + '</span>' : ''}</p>`).join('') +
      `<p class="hint">${esc(ts.note)}</p></div>`);
    if (globalThis.riskHistoryUi && typeof globalThis.riskHistoryUi.attachTransaction === 'function') {
      globalThis.riskHistoryUi.attachTransaction(t);
    }
    $('txRaw').textContent = JSON.stringify(t, null, 2); $('txRaw').classList.add('hidden');
    if (typeof txReplaceOffer === 'function' && (t.status === 'pending' || (t.block == null && !t.status && NET_BY[network]?.family === 'EVM'))) txReplaceOffer(network, hash, false);
  } catch (err) {
    msg($('txMessage'), err.message, 'error'); $('txResult').classList.add('hidden');
    if (err.status === 404 && typeof txReplaceOffer === 'function') txReplaceOffer(network, hash, true);
  }
  finally { $('txLookup').disabled = false; }
}
$('txRawBtn').addEventListener('click', () => $('txRaw').classList.toggle('hidden'));
$('txToCase').addEventListener('click', () => TX && addReferenceToCase('transaction_hash', TX.network + ' transaction', TX.tx_hash, `Status ${TX.status}; ${TX.transfers.length} transfers; risk ${TX.risk.band}`));
const DEFI_LEVEL = {'OFFICIAL CONTRACT': 'badge b-ok', 'FACTORY VERIFIED': 'badge b-ok', 'SIGNATURE ONLY': 'badge b-warn'};
function defiAmounts(e) {
  const f = e.fields, sc = e.scaled || {};
  const keys = Object.keys(f).filter(k => /^(amount|assets|shares|tokens_sold|tokens_bought|debt_to_cover|liquidated_collateral_amount|premium|fee_amount)/.test(k));
  return keys.map(k => `${esc(k)}: ${sc[k] ? esc(sc[k].value) + ' ' + esc(sc[k].symbol || '') : esc(f[k]) + ' <span class="hint">(raw)</span>'}`).join('<br>') || '—';
}
function defiParties(e) {
  const f = e.fields;
  return ['sender', 'recipient', 'to', 'user', 'on_behalf_of', 'liquidator', 'initiator', 'owner', 'receiver', 'buyer', 'dst', 'src', 'token_in', 'token_out', 'token0', 'token1', 'reserve', 'asset', 'collateral_asset', 'debt_asset']
    .filter(k => f[k]).map(k => `${esc(k)}: ${addrLink(TX.network, f[k])}`).join('<br>');
}
function defiActivityNarrative(d) {
  const events = Array.isArray(d && d.events) ? d.events : [];
  if (!events.length) return '<p class="hint">No catalogued DeFi receipt event was decoded. This does not establish that the transaction had no DeFi activity.</p>';
  const txReference = TX && TX.network && TX.tx_hash ? txLink(TX.network, TX.tx_hash) : 'transaction reference unavailable';
  const entries = events.map(e => {
    const item = e && typeof e === 'object' ? e : {};
    const log = Number.isInteger(item.log_index) ? item.log_index : '—';
    const event = esc(item.event || 'unnamed event');
    const action = esc(String(item.action || 'event').replace(/_/g, ' '));
    const contract = item.contract ? addrLink(TX.network, item.contract) : 'contract unavailable';
    const attribution = item.attribution && typeof item.attribution === 'object' ? item.attribution : {};
    const level = ['OFFICIAL CONTRACT', 'FACTORY VERIFIED', 'SIGNATURE ONLY'].includes(attribution.level) ? attribution.level : 'UNVERIFIED';
    const verifiedName = (level === 'OFFICIAL CONTRACT' || level === 'FACTORY VERIFIED') && typeof attribution.protocol === 'string' && attribution.protocol;
    const attributionText = verifiedName
      ? `Attribution: ${esc(level)} — ${esc(attribution.protocol)}${attribution.contract_label ? ' (' + esc(attribution.contract_label) + ')' : ''}.`
      : `Attribution: ${esc(level)}; no protocol attribution is stated.`;
    const hasFields = item.fields && typeof item.fields === 'object';
    const amounts = hasFields ? defiAmounts(item) : 'unavailable';
    const parties = hasFields ? defiParties(item) : '';
    return `<li><b>Log ${esc(log)}:</b> decoded ${event} event (action ${action}) was emitted by ${contract}. Transaction evidence: ${txReference}.<br><span class="hint">${attributionText}</span><br><span class="hint">Decoded amounts: ${amounts}</span>${parties ? '<br><span class="hint">Decoded parties: ' + parties + '</span>' : ''}</li>`;
  }).join('');
  return '<section class="defi-narrative" aria-label="Decoded DeFi activity narrative"><h3 style="font-size:14px;margin-top:12px">Observed activity narrative</h3><p class="hint">This summarizes decoded receipt logs. It is not a complete economic reconstruction, and event signatures alone do not identify a protocol.</p><ol>' + entries + '</ol></section>';
}

function defiSequenceTimeline(d) {
  const events = Array.isArray(d && d.events) ? d.events : [];
  const relevant = events.filter(e => e && ['flash_loan', 'borrow', 'repay', 'swap'].includes(e.action));
  if (!relevant.length) return '<section class="defi-sequence" aria-label="Flash-loan and route sequence"><h3 style="font-size:14px;margin-top:12px">Flash-loan and route sequence</h3><p class="hint">No decoded flash-loan, borrow, swap, or repayment event was returned for this receipt. This does not establish that no DeFi activity occurred.</p></section>';
  const hasLogIndexes = relevant.every(e => Number.isInteger(e.log_index));
  const ordered = relevant.map((event, index) => ({event, index}));
  if (hasLogIndexes) ordered.sort((a, b) => a.event.log_index - b.event.log_index || a.index - b.index);
  const txReference = TX && TX.network && TX.tx_hash ? txLink(TX.network, TX.tx_hash) : 'transaction reference unavailable';
  const link = address => TX && TX.network ? addrLink(TX.network, address) : esc(address);
  let swapIndex = 0;
  const rows = ordered.map(({event: e}) => {
    const f = e.fields && typeof e.fields === 'object' ? e.fields : {};
    let label;
    let route = '';
    if (e.action === 'flash_loan') {
      label = 'Flash-loan event';
      const asset = f.asset || f.token;
      const receiver = f.target || f.recipient;
      route = 'Loan asset: ' + (asset ? link(asset) : 'single asset unavailable') +
        ' · Receiver: ' + (receiver ? link(receiver) : 'unavailable') +
        (f.initiator ? ' · Initiator: ' + link(f.initiator) : '');
    } else if (e.action === 'borrow') label = 'Borrow event; flash-loan relationship unavailable';
    else if (e.action === 'repay') label = 'Repayment event; flash-loan relationship unavailable';
    else {
      swapIndex += 1;
      label = 'Swap event; candidate route hop ' + swapIndex + ', continuity unverified';
      if (f.token_in && f.token_out) route = 'Observed token fields: ' + link(f.token_in) + ' → ' + link(f.token_out);
      else if (f.token0 && f.token1) route = 'Observed pool token pair: ' + link(f.token0) + ' / ' + link(f.token1) + '; swap direction unavailable';
      else route = 'Token route unavailable in decoded event fields';
    }
    const log = Number.isInteger(e.log_index) ? 'log ' + esc(e.log_index) : 'log index unavailable';
    const eventName = esc(e.event || 'unnamed event');
    const contract = e.contract ? (TX && TX.network ? addrLink(TX.network, e.contract) : esc(e.contract)) : 'contract unavailable';
    const amounts = e.fields && typeof e.fields === 'object' ? defiAmounts(e) : 'unavailable';
    return '<li><b>' + esc(log) + ' · ' + esc(label) + ':</b> ' + eventName + ' at ' + contract +
      '. Evidence: ' + txReference + (route ? '<br><span class="hint">' + route + '</span>' : '') +
      '<br><span class="hint">Decoded amounts: ' + amounts + '</span></li>';
  }).join('');
  const orderNote = hasLogIndexes
    ? 'Selected events are ordered by receipt log index.'
    : 'At least one selected event lacks a log index; the API event order is shown and exact positions are unavailable.';
  return '<section class="defi-sequence" aria-label="Flash-loan and route sequence"><h3 style="font-size:14px;margin-top:12px">Flash-loan and route sequence</h3>' +
    '<p class="hint">' + orderNote + ' Receipt order and shared transaction membership do not prove a borrow/use/repay relationship or a continuous aggregator route. The API does not supply those links.' +
    (swapIndex > 1 ? ' The ' + swapIndex + ' swaps may be separate trades or parts of a split route. Hop numbers show display order only and do not identify an aggregator.' : '') +
    '</p><ol>' + rows + '</ol></section>';
}

function balDelta(c) {
  const neg = String(c.raw_delta).startsWith('-');
  const amt = c.delta != null ? c.delta : c.raw_delta + ' (raw)';
  return `<span style="color:${neg ? 'var(--bad,#fa7185)' : 'var(--ok,#3dd598)'}">${neg ? '' : '+'}${esc(amt)}</span> ${esc(c.symbol || '')}`;
}
$('txBalBtn').addEventListener('click', async () => {
  if (!TX) return;
  const button = $('txBalBtn'), panel = $('txBal');
  button.disabled = true; button.textContent = 'Loading…';
  try {
    const d = await api(`/api/v1/intel/balance-changes/${encodeURIComponent(TX.network)}/${encodeURIComponent(TX.tx_hash)}`);
    const net = TX.network;
    panel.innerHTML = (d.status === 'reverted' ? '<div class="message error">Transaction reverted: only the gas fee was charged.</div>' : '') +
      `<p><b>${d.accounts.length}</b> address(es) changed · ${d.token_count} token(s) · gas fee ${esc(d.gas_fee || '0')}</p>` +
      (d.accounts.length ? '<div class="tablewrap">' + table(['Address', 'Changes'], d.accounts.map(a => [
        addrLink(net, a.address) + (a.is_sender ? ' <span class="badge">sender</span>' : ''),
        a.changes.map(c => balDelta(c) + (c.asset !== 'native' ? `<br><span class="hint">${addrLink(net, c.asset)}</span>` : '') + (c.note ? `<br><span class="hint">${esc(c.note)}</span>` : '')).join('<br>')])) + '</div>' : '') +
      (d.nft_transfers.length ? '<h3 style="font-size:14px;margin-top:14px">NFT transfers</h3><div class="tablewrap">' + table(['Collection', 'Token ID', 'From', 'To'],
        d.nft_transfers.map(n => [addrLink(net, n.contract), esc(n.token_id), addrLink(net, n.from_address), addrLink(net, n.to_address)])) + '</div>' : '') +
      `<p class="hint">Source: ${esc(d.source)} · ${esc(d.method)} · Retrieved: ${esc(fmtTime(d.retrieved_at))}</p>` + d.limitations.map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
  } catch (err) {
    panel.innerHTML = `<div class="message error">${esc(err.message)}</div>`;
  } finally { button.disabled = false; button.textContent = 'Show balance changes'; }
});
$('txMevBtn').addEventListener('click', async () => {
  if (!TX) return;
  const button = $('txMevBtn'), panel = $('txMev'), net = TX.network;
  button.disabled = true; button.textContent = 'Checking…';
  try {
    const d = await api(`/api/v1/intel/sandwich/${encodeURIComponent(net)}/${encodeURIComponent(TX.tx_hash)}`);
    const cls = d.verdict === 'SANDWICH PATTERN' ? 'badge b-bad' : 'badge';
    panel.innerHTML = `<p><span class="${cls}">${esc(d.verdict)}</span> · block ${esc(d.block)}${d.position_in_block != null ? ' · position ' + esc(d.position_in_block) : ''} · ${d.target_swaps.length} swap(s) in this transaction</p>` +
      (d.note ? `<p class="hint">${esc(d.note)}</p>` : '') +
      (d.candidates.length ? '<div class="tablewrap">' + table(['Pool', 'Front-run', 'Back-run', 'Matched on', 'Attacker'], d.candidates.map(c => [
        addrLink(net, c.pool) + `<br><span class="hint">${esc(c.pool_kind)}</span>`, txLink(net, c.front_run), txLink(net, c.back_run), esc(c.matched_on),
        addrLink(net, c.attacker_sender || c.attacker_recipient)])) + '</div>' : '') +
      `<p class="hint">Source: ${esc(d.source)} · ${esc(d.method)} · window ±${esc(d.window)} · Retrieved: ${esc(fmtTime(d.retrieved_at))}</p>` + d.limitations.map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
  } catch (err) {
    panel.innerHTML = `<div class="message error">${esc(err.message)}</div>`;
  } finally { button.disabled = false; button.textContent = 'Check for sandwich'; }
});
$('txDefiBtn').addEventListener('click', async () => {
  if (!TX) return;
  const transaction = TX;
  const button = $('txDefiBtn'), panel = $('txDefi');
  button.disabled = true; button.textContent = 'Decoding…';
  try {
    const d = await api(`/api/v1/intel/defi/${encodeURIComponent(TX.network)}/tx/${encodeURIComponent(TX.tx_hash)}`);
    if (transaction !== TX) return;
    renderTxSummary(TX, d);
    const acts = Object.entries(d.actions).map(([k, v]) => `${esc(k.replace('_', ' '))} × ${v}`).join(' · ') || 'none';
    panel.innerHTML = defiActivityNarrative(d) + defiSequenceTimeline(d) + `<p><b>${d.decoded_count}</b> DeFi event(s) of ${d.log_count} log(s) · ${acts}${d.protocols.length ? ' · Protocols: <b>' + d.protocols.map(esc).join(', ') + '</b>' : ''}${d.truncated ? ' · <b>Truncated by safety limits</b>' : ''}</p>` +
      (d.mixer_interaction && d.mixer_interaction.detected ? `<div class="message ${d.mixer_interaction.attributed ? 'error' : ''}"><b>Mixer interaction${d.mixer_interaction.attributed ? ' (official mixer contract)' : ' (mixer-style event, contract not attributed)'}.</b> ${esc(d.mixer_interaction.note)}</div>` : '') +
      (d.events.length ? '<div class="tablewrap">' + table(['Log', 'Action', 'Contract', 'Attribution', 'Parties', 'Amounts'], d.events.map(e => [
        e.log_index ?? '—', esc(e.action.replace('_', ' ')) + `<br><span class="hint">${esc(e.event)}</span>`, addrLink(TX.network, e.contract),
        `<span class="${DEFI_LEVEL[e.attribution.level] || 'badge'}">${esc(e.attribution.level)}</span><br>` +
          (e.attribution.protocol ? `<b>${esc(e.attribution.protocol)}</b> · ${esc(e.attribution.contract_label)}<br><a href="${esc(e.attribution.source_url)}" target="_blank" rel="noopener noreferrer">${esc(e.attribution.source)}</a>` : `<span class="hint">${esc(e.attribution.note)}</span>`),
        defiParties(e), defiAmounts(e)])) + '</div>' : '<p class="hint">No catalogued DeFi event in this receipt. This does not mean no DeFi contract was called.</p>') +
      `<p class="hint">Source: ${esc(d.source)} · Retrieved: ${esc(fmtTime(d.retrieved_at))}</p>` + d.limitations.map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
  } catch (err) {
    if (transaction !== TX) return;
    panel.innerHTML = `<div class="message error">${esc(err.message)}</div>`;
  } finally {
    if (transaction === TX) {
      button.disabled = false;
      button.textContent = 'Decode DeFi events';
    }
  }
});
// S4.9: which code each contract had before the transaction's block, and whether it is the same now.
function contractVersionsMarkup(d, network) {
  const side = v => !v || v.state !== 'read' ? `<span class="badge warn">not read</span><br><small class="hint">${esc(v && v.reason || 'no answer')}</small>`
    : `${esc(v.kind || '—')}${v.code_hash ? `<br><small class="mono" title="keccak-256 of the code">code ${esc(v.code_hash.slice(0, 18))}…</small>` : ''}` +
      (v.implementation ? `<br><small>runs the code of</small> ${addrLink(network, v.implementation)}${v.implementation_code_hash ? `<br><small class="mono">code ${esc(v.implementation_code_hash.slice(0, 18))}…</small>` : '<br><small class="hint">no code there</small>'}` : '') +
      (v.notes || []).map(n => `<br><small class="hint">${esc(n)}</small>`).join('');
  const verdict = r => r.same_now === true ? '<span class="badge">same now</span>' : r.same_now === false ? '<span class="badge warn">changed since</span>' : '<span class="badge warn">unknown</span>';
  const rows = (d.contracts || []).map(r => [addrLink(network, r.address) + `<br><small class="hint">${esc((r.roles || []).join(', '))}</small>`, side(r.before_block), side(r.latest),
    verdict(r) + (r.changes || []).map(c => `<br><small>${esc(c)}</small>`).join('')]);
  const s = d.summary || {};
  return `<p><b>${esc(s.same ?? 0)}</b> the same now · <b>${esc(s.changed ?? 0)}</b> changed since · <b>${esc(s.unknown ?? 0)}</b> unknown · read at block ${esc(d.read_at_block)}, the block before the transaction</p>` +
    ((s.changed_in_transaction || []).length ? `<div class="message error">The code behind ${s.changed_in_transaction.map(a => addrLink(network, a)).join(', ')} changed during this transaction (Upgraded event).</div>` : '') +
    '<div class="tablewrap">' + table(['Contract', `Before block ${d.block}`, 'Latest block', 'Compared'], rows) + '</div>' +
    ((d.not_checked || []).length ? `<p class="hint">${d.not_checked.length} more contract(s) of this transaction were not checked (limit reached).</p>` : '') +
    (d.limitations || []).map(x => `<p class="hint">• ${esc(x)}</p>`).join('') + `<p class="hint">Source: ${esc(d.source || '—')}</p>`;
}
function executionReplayMarkup(data, network) {
  const payload = data && typeof data === 'object' ? data : {};
  const frames = Array.isArray(payload.calls) ? payload.calls : [];
  const native = Array.isArray(payload.internal_transfers) ? payload.internal_transfers : [];
  const tokens = Array.isArray(payload.token_transfers) ? payload.token_transfers : [];
  const frameByIndex = new Map();
  for (const frame of frames) {
    if (!frame || !Number.isSafeInteger(frame.index) || frame.index < 0) continue;
    // Keep repeated indexes ambiguous even if a later frame looks valid.
    frameByIndex.set(frame.index, frameByIndex.has(frame.index) ? null : frame);
  }
  const nativeByIndex = new Map(), tokenByIndex = new Map();
  let excluded = 0;
  function attach(source, target) {
    for (const transfer of source) {
      const index = transfer && transfer.call_index;
      const frame = Number.isInteger(index) ? frameByIndex.get(index) : null;
      if (!frame || frame.reverted === true || transfer.reverted === true) { excluded += 1; continue; }
      if (!target.has(index)) target.set(index, []);
      target.get(index).push(transfer);
    }
  }
  attach(native, nativeByIndex);
  attach(tokens, tokenByIndex);
  const link = address => address && network ? addrLink(network, address) : esc(address || 'unavailable');
  const transferItems = (index) => {
    const items = [];
    for (const movement of nativeByIndex.get(index) || []) {
      items.push('<li>Provider-reported effective internal native movement: ' + link(movement.from_address) + ' → ' +
        link(movement.to_address) + ' · ' + esc(movement.amount ?? 'unavailable') + ' native</li>');
    }
    for (const transfer of tokenByIndex.get(index) || []) {
      items.push('<li>Provider-reported ' + esc(transfer.standard || 'token Transfer event') + ' (raw amount): ' +
        link(transfer.from_address) + ' → ' + link(transfer.to_address) + ' · ' + link(transfer.contract) +
        ' · ' + esc(transfer.raw_amount ?? 'unavailable') + '</li>');
    }
    return items.length ? '<ul>' + items.join('') + '</ul>' : '';
  };
  const allIndexesAvailable = frames.every(frame => Number.isInteger(frame && frame.index));
  const ordered = frames.slice();
  if (allIndexesAvailable) ordered.sort((a, b) => a.index - b.index);
  const steps = ordered.map(frame => {
    const index = Number.isInteger(frame && frame.index) ? frame.index : 'unavailable';
    const depth = Number.isInteger(frame && frame.depth) ? Math.max(0, Math.min(8, frame.depth)) : 0;
    const reverted = frame && frame.reverted === true;
    const status = reverted ? 'Reverted frame — effects did not take effect' : frame && frame.error ? 'Provider reported call error' : 'Provider trace frame';
    const method = frame && frame.method_id ? esc(frame.method_id) : 'method unavailable';
    const nativeValue = frame && frame.value_native != null && !/^0+(?:\.0+)?$/.test(String(frame.value_native))
      ? '<span class="hint">· value ' + esc(frame.value_native) + ' native</span>' : '';
    const error = frame && (frame.error || frame.revert_reason)
      ? '<p class="hint">Provider error/revert: ' + esc([frame.error, frame.revert_reason].filter(Boolean).join(': ')) + '</p>' : '';
    const logs = Number.isInteger(frame && frame.log_count) ? frame.log_count : null;
    const logText = logs == null ? 'log count unavailable' : logs + ' provider log(s) attached';
    const movements = reverted ? '' : transferItems(index);
    return '<li class="execution-replay-step" data-call-index="' + esc(index) + '" style="margin-inline-start:' + (depth * 14) + 'px">' +
      '<b>Frame ' + esc(index) + '</b> · parent ' + esc(frame && frame.parent_index != null ? frame.parent_index : '—') +
      ' · depth ' + depth + ' · ' + esc(frame && frame.type || 'CALL') + ' · ' + esc(status) + '<br>' +
      link(frame && frame.from) + ' → ' + link(frame && frame.to) + ' · method ' + method + ' ' + nativeValue +
      '<p class="hint">' + esc(logText) + '</p>' + error + movements + '</li>';
  }).join('');
  const empty = !steps ? '<p class="hint">No provider call frames were returned. No execution replay or intermediate state is available.</p>' : '<ol>' + steps + '</ol>';
  const limited = payload.truncated === true ? '<p class="message">Provider trace was truncated; the view contains only returned frames and movements.</p>' : '';
  const excludedNote = excluded ? '<p class="hint">' + excluded + ' movement record(s) had no safe, non-reverted call-frame match and were excluded from the replay.</p>' : '';
  return '<section class="execution-replay" aria-label="Provider execution evidence replay"><h3 style="font-size:14px;margin-top:14px">Observed execution steps</h3>' +
    '<p class="hint">' + (allIndexesAvailable ? 'Ordered by provider call-frame index. ' : 'Provider frame order shown; one or more frame indexes are unavailable. ') + 'This is execution evidence, not a simulation. No intermediate balance/state snapshots are supplied; the state diff below is transaction-wide before/after only. Nested frames are not timestamps.</p>' +
    limited + excludedNote + empty + '</section>';
}

$('txExecutionBtn').addEventListener('click', async () => {
  if (!TX) return;
  const button = $('txExecutionBtn'), panel = $('txExecution');
  button.disabled = true; button.textContent = 'Tracing…';
  panel.innerHTML = '<p class="hint">Requesting a bounded callTracer result from the configured RPC provider…</p>';
  try {
    const d = await api(`/api/v1/intel/tx/${encodeURIComponent(TX.network)}/${encodeURIComponent(TX.tx_hash)}/execution`);
    const rows = d.calls.map(c => [
      c.index,
      c.parent_index == null ? '—' : c.parent_index,
      c.depth,
      esc(c.type),
      addrLink(TX.network, c.from),
      addrLink(TX.network, c.to),
      esc(c.value_native),
      c.gas_used ?? '—',
      esc(c.method_id || '—'),
      esc([c.error, c.revert_reason].filter(Boolean).join(': ') || '—') + (c.reverted && !c.error ? ' <span class="hint">(inside reverted frame)</span>' : '')
    ]);
    const net = TX.network;
    panel.innerHTML = (d.status === 'reverted' ? `<div class="message error">Transaction reverted${d.revert_reason ? ': ' + esc(d.revert_reason) : ''}. No value movement in it took effect.</div>` : '') +
      `<p><b>${d.call_count}</b> call frame(s) (${d.reverted_call_count || 0} reverted) · <b>${d.internal_transfer_count}</b> effective internal native-value movement(s) · ${d.truncated ? '<b>Truncated by safety limits</b>' : 'Within trace limits'}${d.malformed_nodes ? ` · ${d.malformed_nodes} malformed provider item(s) skipped` : ''}</p>` +
      `<div class="kv"><div><small>Receipt gas used</small><b>${d.receipt_gas_used == null ? 'Unavailable' : Number(d.receipt_gas_used).toLocaleString()}</b></div><div><small>Transaction fee</small><b>${d.transaction_fee_native == null ? 'Unavailable' : esc(d.transaction_fee_native) + ' ' + esc(d.fee_asset || TX.fee_asset || '')}</b></div></div>` +
      (d.gas_profile?.length ? '<h3 style="font-size:14px;margin-top:14px">Highest gas-reported call frames</h3>' +
        '<div class="tablewrap">' + table(['Frame', 'Parent', 'Depth', 'Type', 'Contract', 'Method', 'Gas used', 'Gas limit'], d.gas_profile.map(x => [
          x.index, x.parent_index == null ? '—' : x.parent_index, x.depth, esc(x.type), addrLink(TX.network, x.to),
          esc(x.method_id || '—'), Number(x.gas_used).toLocaleString(), x.gas_limit == null ? '—' : Number(x.gas_limit).toLocaleString()
        ])) + '</div>' + `<p class="hint">${esc(d.gas_profile_note)}</p>` : '<p class="hint">No provider-reported per-frame gas values are available.</p>') +
      executionReplayMarkup(d, net) +
      '<div class="tablewrap">' + table(['#', 'Parent', 'Depth', 'Type', 'From', 'To', 'Native value', 'Gas used', 'Method', 'Error / revert'], rows) + '</div>' +
      (d.internal_transfers.length ? '<h3 style="font-size:14px;margin-top:14px">Internal native-value movements</h3>' +
        '<div class="tablewrap">' + table(['From', 'To', 'Amount', 'Call type', 'Method'], d.internal_transfers.map(x => [addrLink(TX.network, x.from_address), addrLink(TX.network, x.to_address), esc(x.amount), esc(x.type), esc(x.method_id || '—')])) + '</div>' : '') +
      ((d.reverted_internal_transfers || []).length ? `<p class="hint">${d.reverted_internal_transfers.length} native-value movement(s) inside reverted frames did not take effect and are excluded.</p>` : '') +
      ((d.token_transfers || []).length ? '<h3 style="font-size:14px;margin-top:14px">Token Transfer events by call frame</h3>' +
        '<div class="tablewrap">' + table(['Call #', 'Token contract', 'From', 'To', 'Raw amount'], d.token_transfers.map(x => [x.call_index, addrLink(net, x.contract), addrLink(net, x.from_address), addrLink(net, x.to_address), esc(x.raw_amount)])) + '</div>' : '') +
      `<p class="hint">Event logs: ${esc(d.log_correlation || '—')}</p>` +
      '<p><button class="btn secondary" type="button" id="txStateDiffBtn">Balance changes (state diff)</button> <button class="btn secondary" type="button" id="txVersionsBtn" title="Counts as one search">Contract versions at this block</button></p><div id="txStateDiff"></div><div id="txVersions" aria-live="polite"></div>' +
      `<p class="hint">Source: ${esc(d.source)} · Retrieved: ${esc(fmtTime(d.retrieved_at))}</p>` +
      d.limitations.map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
    $('txStateDiffBtn').addEventListener('click', async ev => {
      const out = $('txStateDiff'); ev.target.disabled = true; out.innerHTML = '<p class="hint">Requesting prestateTracer diff…</p>';
      try {
        const sd = await api(`/api/v1/intel/execution/${encodeURIComponent(net)}/${encodeURIComponent(TX.tx_hash)}/state-diff`);
        out.innerHTML = `<p class="hint">${esc(sd.state)} · ${sd.account_count} account(s)${sd.truncated ? ' · truncated' : ''}</p>` +
          '<div class="tablewrap">' + table(['Address', 'Before', 'After', 'Native change', 'Storage slots changed', 'Notes'], sd.accounts.map(a => [addrLink(net, a.address),
            esc(a.balance_before ?? '—'), esc(a.balance_after ?? '—'), esc(a.native_delta ?? '—'), a.storage_slots_changed,
            esc([a.created && 'created', a.destroyed && 'destroyed', a.code_changed && 'code changed'].filter(Boolean).join(', ') || '—')])) + '</div>' +
          sd.limitations.map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
      } catch (err) { out.innerHTML = `<div class="message error">${esc(err.message)}</div>`; }
      finally { ev.target.disabled = false; }
    });
    $('txVersionsBtn').addEventListener('click', async ev => {
      const out = $('txVersions'); ev.target.disabled = true; out.innerHTML = '<p class="hint">Reading the code before the block and now…</p>';
      try {
        out.innerHTML = contractVersionsMarkup(await api(`/api/v1/intel/execution/${encodeURIComponent(net)}/${encodeURIComponent(TX.tx_hash)}/contract-versions`), net);
      } catch (err) { out.innerHTML = `<div class="message error">${esc(err.message)}</div>`; }
      finally { ev.target.disabled = false; }
    });
  } catch (err) {
    panel.innerHTML = `<div class="message error">${esc(err.message)}</div><p class="hint">A provider may disable debug tracing. No trace result does not mean no internal calls occurred.</p>`;
  } finally {
    button.disabled = false; button.textContent = 'Trace execution';
  }
});

// ------------------------------------------------------------------ graph
const G = {network: null, seed: null, nodes: new Map(), edges: [], view: {x: 0, y: 0, k: 1}, selected: null, highlight: new Set(), direction: 'forward', trace: null, gaps: []};
// Dashed endpoints represent trace limitations only; they never represent an observed transfer.
function traceGapRecords(nodes) {
  return (nodes || []).filter(n => n && n.address && (
    n.expanded === false || ['PARTIAL', 'ERROR', 'UNKNOWN'].includes(n.history_coverage)
  )).map(n => ({
    address: n.address,
    coverage: n.history_coverage || 'UNKNOWN',
    source: n.source || null,
    source_url: /^https?:\/\//i.test(n.source_url || '') ? n.source_url : null,
    retrieved_at: n.retrieved_at || null,
    reason: n.error
      ? 'The provider request failed for this address; no next transfer is asserted.'
      : n.expanded === false
        ? 'The trace stopped before this address was expanded; no next transfer is asserted.'
        : 'Provider-indexed history is partial or unknown; no next transfer is asserted.'
  }));
}
function mergeTrace(t, parentAddr) {
  G.network = t.network; G.trace = t;
  t.nodes.forEach(n => { const ex = G.nodes.get(n.address);
    if (!ex) G.nodes.set(n.address, {...n, parent: n.address === t.seed ? (parentAddr ?? null) : (parentAddr || t.seed), hop: parentAddr ? (G.nodes.get(parentAddr)?.hop || 0) + n.hop : n.hop});
    else Object.assign(ex, {labels: n.labels, code: n.code, sanctions: n.sanctions, flagged: n.flagged, expanded: n.expanded,
      history_coverage: n.history_coverage, history_complete: n.history_complete, source: n.source,
      source_url: n.source_url, retrieved_at: n.retrieved_at, returned_transfers: n.returned_transfers,
      next_page_available: n.next_page_available, coverage_note: n.coverage_note, error: n.error}); });
  const key = e => [e.tx_hash, e.from, e.to, e.asset, e.contract || '', e.amount].join('|'), keys = new Set(G.edges.map(key));  // equal transfers of one trace all stay
  t.edges.forEach(e => { if (!keys.has(key(e))) G.edges.push(e); });
  G.gaps = traceGapRecords([...G.nodes.values()]);
}
// S3.22.06: graph templates pre-fill the trace form.
let TRACE_TEMPLATES = [];
async function loadTraceTemplates() {
  if (TRACE_TEMPLATES.length || !$('trTemplate')) return;
  try { TRACE_TEMPLATES = (await api('/api/v1/intel/trace-templates')).templates;
    $('trTemplate').insertAdjacentHTML('beforeend', TRACE_TEMPLATES.map(t => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join('')); }
  catch { /* the form still works with custom settings */ }
}
if ($('trTemplate')) {
  $('trTemplate').addEventListener('focus', loadTraceTemplates);
  $('trTemplate').addEventListener('change', () => {
    const t = TRACE_TEMPLATES.find(x => x.id === $('trTemplate').value);
    if (!t) { $('trTemplateHint').textContent = ''; return; }
    $('trDir').value = t.direction; $('trHops').value = String(t.max_hops); $('trMax').value = String(t.max_addresses);
    $('trSeed').placeholder = t.seed_hint; $('trTarget').required = t.needs_target;
    $('trTemplateHint').textContent = 'Read first: ' + t.read_first;
  });
  document.addEventListener('amlpro:workspace-ready', loadTraceTemplates);
}
$('traceForm').addEventListener('submit', async e => {
  e.preventDefault();
  const body = {network: $('trNetwork').value, seed: $('trSeed').value.trim(), direction: $('trDir').value, max_hops: Number($('trHops').value),
    max_addresses: Number($('trMax').value), asset: $('trAsset').value.trim() || null, min_amount: $('trMin').value.trim() || null,
    date_from: $('trFrom').value || null, date_to: $('trTo').value ? $('trTo').value + 'T23:59:59' : null, target: $('trTarget').value.trim() || null, through_services: Boolean($('trThrough')?.checked)};
  runTrace(body);
});
let traceRun = null;  // the running trace, so that it can be cancelled
// One trace from start to end. A cancelled one changes nothing on the page.
async function runTrace(body) {
  traceRun?.abort();
  const mine = traceRun = new AbortController();
  $('trGo').disabled = true; $('trCancel').classList.remove('hidden'); $('trChoices').innerHTML = '';
  msg($('traceMessage'), body.resume ? 'Going on… the wallets that were not opened yet are read.' : 'Tracing… each hop queries the source, this can take up to a minute.', '');
  try {
    const t = await api('/api/v1/intel/trace', {method: 'POST', body: JSON.stringify(body), signal: mine.signal});
    if (traceRun !== mine) return;
    G.nodes = new Map(); G.edges = []; G.seed = t.seed; G.direction = t.direction; G.highlight = new Set(); mergeTrace(t, null);
    $('traceMessage').classList.add('hidden'); renderGraph(true); renderTraceTables(t); $('trChoices').innerHTML = traceResumeHtml(t);
    const go = $('trContinue'); if (go) go.addEventListener('click', () => runTrace({...body, resume: t.resume.id}));
    if (t.target) notify(t.target_found ? 'Path to target found and highlighted' : t.target_connection ? 'The target is connected, but no chain of payments leads to it' : 'No path to the target within the traced hops', t.target_found ? 'success' : 'error');
    if (t.path_to_target) highlightPath(t.path_to_target);
  } catch (err) {
    if (traceRun !== mine) return;
    if (mine.signal.aborted) return msg($('traceMessage'), 'Cancelled. Nothing on this page changed. The request had already been sent, so its wallet search can still count.', '');
    msg($('traceMessage'), err.message, 'error');
    if (err.detail?.choices) { $('trChoices').innerHTML = traceChoicesHtml(err.detail, body.network);
      $('trChoices').querySelectorAll('[data-choice]').forEach(el => el.addEventListener('click', () => {
        const c = err.detail.choices[Number(el.dataset.choice)], next = {...body};
        if (err.detail.code === 'choose_asset') { next.asset = c.contract || c.asset; $('trAsset').value = next.asset; }
        else { next.seed = c.address; $('trSeed').value = c.address; if (err.detail.date_from && !(next.date_from > err.detail.date_from)) next.date_from = err.detail.date_from; if (err.detail.date_to && !(next.date_to < err.detail.date_to)) next.date_to = err.detail.date_to; }
        runTrace(next);
      })); }
  } finally { if (traceRun === mine) { traceRun = null; $('trGo').disabled = false; $('trCancel').classList.add('hidden'); } }
}
$('trCancel')?.addEventListener('click', () => traceRun?.abort());
// Several wallets or tokens fit: the investigator chooses, nothing is guessed (S3.1).
function traceChoicesHtml(d, network) {
  return `<div class="tablewrap">${table(['', d.code === 'choose_asset' ? 'Contract' : 'Wallet', 'What it did'], d.choices.map((c, i) => [`<button type="button" class="btn secondary sm" data-choice="${i}">Use this</button>`,
    `<span class="mono" style="overflow-wrap:anywhere">${esc(c.address || c.contract || 'The network’s own coin')}</span>`,
    c.transfers.length ? `${c.way === 'sent' ? 'Sent' : 'Received'} ${c.transfers.map(t => `${esc(t.amount ?? 'unknown')} ${esc(t.asset)}`).join(', ')}` : `${esc(c.transfers)} transfer(s) in the start wallet’s history`]))}</div>` +
    (d.choices_left_out ? `<p class="hint">${esc(d.choices_left_out)} more are not listed.</p>` : '');
}
function traceResumeHtml(t) {
  const from = t.started_from ? `<p class="hint">Started from transaction ${txLink(t.network, t.started_from.tx_hash)}: only ${t.direction === 'backward' ? 'earlier' : 'later'} transfers are followed.</p>` : '';
  return from + (t.resume ? `<p>${esc(t.resume.unopened)} wallet(s) within these hops were not opened, because the trace reached a limit. <button type="button" class="btn secondary" id="trContinue">Continue</button> <span class="hint">Opens up to as many wallets again and uses one more wallet search. Possible until ${esc(fmtTime(t.resume.until))}.</span></p>` : '');
}
function landedHtml(d) {
  if (!d) return '<p class="hint">Run a forward trace to see where funds landed.</p>';
  if (!d.available) return `<p class="hint">${esc(d.reason || 'Not available for this trace.')}</p>`;
  const amt = r => r.map(x => `${esc(x.amount)} ${esc(x.asset)}${x.share_of_sent > 100 ? ' <span class="hint">(more than the start wallet sent, so other money is in it; see the range below)</span>' : x.share_of_sent != null ? ` <span class="hint">(${esc(x.share_of_sent)}% of sent)</span>` : ''}`).join('<br>');
  const sent = (d.seed_sent || []).map(x => `${esc(x.amount)} ${esc(x.asset)}`).join(', ') || '—';
  if (!d.categories.length) return `<p>Seed sent in the first hop: <b>${sent}</b></p><p class="hint">No labelled destination was reached within the traced hops${d.unlabelled_endpoints ? `; ${esc(d.unlabelled_endpoints)} unlabelled end address(es) can be traced further` : ''}.</p><p class="hint">${esc(d.note)}</p>`;
  const rows = [];
  d.categories.forEach(c => c.entities.forEach((e, i) => rows.push([
    i === 0 ? `<b>${esc(c.category)}</b><br><span class="hint">${amt(c.received)}</span>` : '',
    esc(e.entity) + (e.source ? `<br><span class="hint">label: ${esc(e.source)}</span>` : ''), amt(e.received),
    e.addresses.map(a => `${addrLink(G.network, a.address)} <span class="hint">hop ${esc(a.hop)} · ${esc(a.deposits.length)} transfer(s)</span>`).join('<br>')])));
  return `<p>Seed sent in the first hop: <b>${sent}</b></p>` + table(['Category', 'Entity', 'Received', 'Deposit addresses'], rows) +
    (d.unlabelled_endpoints ? `<p class="hint">${esc(d.unlabelled_endpoints)} unlabelled end address(es) were not expanded; trace them further or add labels.</p>` : '') +
    `<p class="hint">${esc(d.note)}</p>`;
}
function pathExplanationHtml(explanation) {
  if (!explanation) return '<p class="hint">Select a target address when running a trace to see path evidence.</p>';
  const evidence = new Map((explanation.evidence || []).map(item => [item.id, item]));
  const findings = (explanation.findings || []).map(f => {
    const cited = (f.evidence_ids || []).map(id => evidence.get(id)).filter(Boolean);
    const refs = cited.map(e => `<li><b>${esc(e.id)}</b> · ${esc(e.network)} · ${esc(e.tx_hash || 'transaction hash unavailable')} · ${esc(e.from_address || 'unknown sender')} → ${esc(e.to_address || 'unknown recipient')} · ${esc(e.amount ?? 'amount unavailable')} ${esc(e.asset || '')} · source: ${esc(e.source || 'unknown source')}</li>`).join('');
    return `<div class="ind"><b>${esc(f.title)}</b><p>${esc(f.statement)}</p>${refs ? `<ul>${refs}</ul>` : '<p class="hint">No linked transfer evidence.</p>'}</div>`;
  }).join('');
  const withheld = (explanation.withheld || []).map(item => `<li>${esc(item.id)}: ${esc(item.reason)}</li>`).join('');
  const gaps = (explanation.data_gaps || []).map(gap => `<li>${esc(gap)}</li>`).join('');
  const empty = explanation.status === 'no_path_found'
    ? '<p class="hint">No path was returned within the requested trace bounds. This is not proof that no connection exists.</p>'
    : explanation.status === 'insufficient_evidence' ? '<p class="hint">No evidence-supported selected path is available.</p>' : '';
  return `${empty}${findings}${withheld ? `<p><b>Withheld steps</b></p><ul>${withheld}</ul>` : ''}${gaps ? `<p><b>Coverage and data gaps</b></p><ul>${gaps}</ul>` : ''}<p class="hint">Observed value movement does not establish common ownership, control, intent, or criminality.</p>`;
}
function recordReconciliationHtml(r) {
  if (!r) return '<p class="hint">Record reconciliation metadata is unavailable in this saved trace.</p>';
  const rows = [
    ['Provider records returned', r.provider_records_returned],
    ['Non-object rows skipped', r.non_object_records_skipped],
    ['Overlapping-page duplicates removed', r.overlapping_page_duplicates_removed],
    ['Rows of a replaced block left out', r.replaced_block_records],
    ['Failed transactions (nothing moved)', r.failed_transaction_records],
    ['Suspected spam left out', r.suspected_spam_records],
    ['Malformed direction rows', r.malformed_direction_records],
    ['Rows excluded by trace direction', r.direction_filtered_records],
    ['Rows excluded by asset', r.asset_filtered_records],
    ['Rows excluded by amount', r.amount_filtered_records],
    ['Rows excluded by date', r.date_filtered_records],
    ['Rows excluded by endpoint', r.endpoint_filtered_records],
    ['Left out: before the traced money arrived', r.time_order_records],
    ['Of the target wallet, from wallets that were not reached', r.target_side_records],
    ['Repeated movements suppressed across histories', r.cross_history_duplicates_suppressed],
    ['Movement rows included', r.movement_records_included],
    ['Included rows without transaction hash', r.included_records_missing_transaction_hash],
    ['Reconciled returned rows', r.reconciled_records],
    ['Unaccounted returned rows', r.unaccounted_records],
  ].map(([label, count]) => [esc(label), esc(count ?? 'Unavailable')]);
  const state = r.complete === true ? 'Returned rows reconciled' : 'Returned rows not fully reconciled';
  return `<details><summary>${esc(state)}</summary>${table(['Record accounting', 'Count'], rows)}<p class="hint">${esc(r.note || 'Counts cover fetched provider pages only; they do not establish complete chain history or unique fund continuity.')}</p></details>`;
}
// Why the target has a path, which one is shown, or why a connection is not a path (S3.7).
function targetNoteHtml(t) {
  const way = p => esc(p.map(short).join(' → '));
  if (t.target_connection) return `<div class="message"><b>Connected, but not by a chain of payments</b><p>${esc(t.target_connection.reason)}</p><p class="hint">${way(t.target_connection.path)}</p></div>`;
  return t.target_shortest ? `<p class="hint">The path shown is the one that the records support best. A shorter one exists with weaker evidence: ${way(t.target_shortest)}. Being short proves nothing.</p>` : '';
}
function renderTraceTables(t) {
  if ($('gPathExplanation')) $('gPathExplanation').innerHTML = targetNoteHtml(t) + pathExplanationHtml(t.path_explanation) + (t.path_to_target && globalThis.fundRange ? globalThis.fundRange.forWallet(t, t.target) : '') + pathConfidenceHtml(t.target_confidence, t.path_confidence_rule);
  if ($('gLanded')) $('gLanded').innerHTML = landedHtml(t.destinations);
  if (globalThis.fundRange) globalThis.fundRange.show(t);
  $('gExposure').innerHTML = t.exposures.length ? table(['Address', 'Exposure', 'Hop', 'Reason', 'Path'], t.exposures.map(x => [addrLink(G.network, x.address), `<span class="badge ${x.exposure === 'Connection only' ? 'b-warn' : 'b-bad'}">${esc(x.exposure)}</span>${x.connection_note ? `<br><span class="hint">${esc(x.connection_note)}</span>` : ''}`, x.hop, esc(x.sanctions + (x.labels.length ? ' · ' + x.labels.join(', ') : '')), esc((x.path || []).map(short).join(' → ')) + pathConfidenceHtml(x.confidence, t.path_confidence_rule) + pathEvidenceHtml(x)]))
    : `<p class="hint">No sanctioned or high-risk-labelled address reached${t.summary.sanctions_dataset ? '' : ' (no sanctions dataset loaded — screening incomplete)'}. No match does not mean safe.</p>`;
  const de = t.dead_ends;
  if (de && de.endpoints.length) $('gExposure').insertAdjacentHTML('beforeend', '<details class="mt"><summary class="hint"><b>Why the trace stops</b> (' +
    `${esc(de.endpoints.length)} endpoints, ${esc(de.artificial_endpoints)} only because of limits or missing history)</summary>` +
    table(['Endpoint', 'Hop', 'Reason', 'Next step'], de.endpoints.slice(0, 100).map(x => [addrLink(G.network, x.address), x.hop,
      esc(x.reason.replace(/_/g, ' ')) + (x.labels.length ? ` <span class="hint">${x.labels.map(esc).join(', ')}</span>` : ''), esc(x.next_step)])) +
    `<p class="hint">${esc(de.note)}</p></details>`);
  const cp = t.completeness;
  $('gGapBadge').textContent = cp ? `${cp.gap_count} gap(s)` : '—'; $('gGapBadge').className = 'badge ' + (cp && cp.gap_count ? 'b-warn' : 'b-ok');
  $('gGaps').innerHTML = !cp ? '<p class="hint">Gap check is available for new traces.</p>' :
    (cp.gaps.length ? cp.gaps.map(g => `<details class="ind ${g.severity === 'important' ? 'on' : ''}"><summary>${g.severity === 'important' ? '⚠ ' : 'ⓘ '}${esc(g.title)}</summary>` +
      `<p>${esc(g.detail)}</p><p><b>Suggested next step:</b> ${esc(g.suggested_next_step)}</p>` +
      (g.addresses.length ? `<p><b>Addresses:</b> ${g.addresses.map(a => addrLink(G.network, a)).join(', ')}</p>` : '') + '</details>').join('')
      : '<div class="empty">None of the checks found a gap.</div>') + `<p class="hint">${esc(cp.notice)}</p>`;
  const s = t.summary;
  const coverage = t.data_coverage;
  const coverageHtml = coverage
    ? `<div class="message ${coverage.status === 'COMPLETE' ? 'success' : 'error'}"><b>Retrieved-page coverage: ${esc(coverage.status)}</b>
        <div>${coverage.complete_histories} complete · ${coverage.partial_histories} partial · ${coverage.unknown_histories} unknown · ${coverage.failed_histories} failed</div>
        <div>${coverage.addresses_with_more_history} address(es) have another history page available.</div>
        <small>COMPLETE applies only to returned address-history pages; it does not mean full-chain coverage or a complete investigation.</small></div>` +
      (coverage.per_address?.length ? `<details><summary>Provider provenance (${coverage.per_address.length} address histories)</summary>` +
        table(['Address', 'Coverage', 'Transfers', 'More pages', 'Why it stopped', 'Source', 'Retrieved'], coverage.per_address.map(p => {
          const source = p.source_url && /^https?:\/\//i.test(p.source_url)
            ? `<a href="${esc(p.source_url)}" target="_blank" rel="noopener noreferrer">${esc(p.source || 'Source')}</a>`
            : esc(p.source || 'Unknown');
          return [addrLink(G.network, p.address), esc(p.complete_history === true && !p.next_page_available ? 'COMPLETE' : p.complete_history === false || p.next_page_available ? 'PARTIAL' : 'UNKNOWN'),
            p.returned_transfers, p.next_page_available ? 'Yes' : 'No', esc(stopReasons(p)), source, esc(fmtTime(p.retrieved_at))];
        })) + '</details>' : '')
    : '<p class="hint">Provider coverage metadata is not present in this saved graph snapshot.</p>';
  $('gSummary').innerHTML = `<div class="kv" style="grid-template-columns:repeat(2,1fr)"><div><small>Addresses</small><b>${s.addresses}</b></div><div><small>Transfers</small><b>${s.transfers}</b></div><div><small>Expanded</small><b>${s.expanded}</b></div><div><small>Truncated</small><b>${s.truncated ? 'Yes' : 'No'}</b></div></div>` + coverageHtml + recordReconciliationHtml(t.record_reconciliation) +
    (t.errors.length ? `<div class="message error">${t.errors.length} address(es) could not be queried: ${esc(t.errors[0].error)}</div>` : '') + t.limitations.map(l => `<p class="hint">• ${esc(l)}</p>`).join('');
  $('gEdges').innerHTML = table(['Hop', 'From', 'To', 'Asset', 'Amount', 'Time', 'Transaction', 'Source', 'Retrieved'], G.edges.map(e => [e.hop, addrLink(G.network, e.from), addrLink(G.network, e.to), esc(e.asset), esc(e.amount), esc(fmtTime(e.timestamp)), txLink(G.network, e.tx_hash), esc(e.source || 'Unknown'), esc(fmtTime(e.retrieved_at))]));
  const assets = [...new Set(G.edges.map(e => e.asset))];
  $('gAsset').innerHTML = '<option value="">All assets</option>' + assets.map(a => `<option>${esc(a)}</option>`).join('');
  if (globalThis.traceVerify) globalThis.traceVerify.reset(t);
  if (globalThis.findingReview) globalThis.findingReview.show(t);
  $('gCaption').textContent = `${netName(G.network)} · seed ${short(G.seed)} · ${G.direction} · from retrieved records (${fmtTime(t.generated_at)})`;
}
function layout() {
  const side = new Map([[G.seed, 0]]), adj = new Map();
  G.edges.forEach(e => { (adj.get(e.from) || adj.set(e.from, []).get(e.from)).push([e.to, 1]); (adj.get(e.to) || adj.set(e.to, []).get(e.to)).push([e.from, -1]); });
  const q = [G.seed];
  while (q.length) { const a = q.shift(); for (const [b, dir] of adj.get(a) || []) if (!side.has(b)) { side.set(b, side.get(a) + dir); q.push(b); } }
  const cols = new Map();
  G.nodes.forEach((n, a) => { const c = side.has(a) ? side.get(a) : n.hop; n.col = c; (cols.get(c) || cols.set(c, []).get(c)).push(n); });
  cols.forEach((list, c) => list.forEach((n, i) => { n.x = c * 220; n.y = (i - (list.length - 1) / 2) * 70; }));
}
function visible(e) {
  const a = $('gAsset').value, m = parseFloat($('gMin').value), h = Number($('gHop').value);
  return (!a || e.asset === a) && (isNaN(m) || parseFloat(e.amount) >= m) && e.hop <= h;
}
function renderGraph(fit) {
  layout(); const vp = $('gViewport');
  const edges = G.edges.filter(visible), shown = new Set([G.seed]); edges.forEach(e => { shown.add(e.from); shown.add(e.to); });
  const q = $('gSearch').value.trim().toLowerCase();
  let out = '<defs><marker id="arrow" viewBox="0 0 10 10" refX="22" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="#a07a40"/></marker></defs>';
  const position = new Map(G.edges.map((e, i) => [e, i]));
  edges.forEach(e => { const a = G.nodes.get(e.from), b = G.nodes.get(e.to); if (!a || !b) return;
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2 - 18, idx = position.get(e);
    const hl = G.highlight.has(e.from) && G.highlight.has(e.to);
    const label = `${e.amount} ${e.asset} · ${e.timestamp || 'time unavailable'} · ${e.tx_hash}`;
    out += `<g class="gedge ${hl ? 'hl' : ''} ${G.highlight.size && !hl ? 'dim' : ''}" data-edge="${idx}" role="button" tabindex="0" aria-label="Open transaction evidence: ${esc(label)}" style="cursor:pointer"><path d="M${a.x},${a.y} Q${mx},${my} ${b.x},${b.y}" marker-end="url(#arrow)"><title>${esc(label)}</title></path></g>`; });
  G.gaps.filter(g => shown.has(g.address)).forEach((gap, i) => {
    const n = G.nodes.get(gap.address); if (!n) return;
    const x = n.x + 42, y = n.y + 30 + (i % 4) * 13;
    out += `<g class="ggap" data-gap="${esc(gap.address)}" role="button" tabindex="0" aria-label="Open unresolved trace coverage for ${esc(gap.address)}" style="cursor:pointer"><path d="M${n.x + 13},${n.y} Q${x},${y} ${x + 28},${y}" fill="none" stroke="#e3ae54" stroke-width="2" stroke-dasharray="5 4"/><circle cx="${x + 28}" cy="${y}" r="8" fill="#241409" stroke="#e3ae54"/><text x="${x + 28}" y="${y + 4}" text-anchor="middle" fill="#e3ae54" font-size="11">?</text></g>`;
  });
  G.nodes.forEach((n, a) => { if (!shown.has(a)) return;
    const fill = a === G.seed ? '#433e15' : n.flagged ? '#5a1f2c' : (n.labels || []).length ? '#44361e' : '#492f17';
    const stroke = a === G.seed ? '#4fe0b3' : n.flagged ? '#ff8fa3' : (n.labels || []).length ? '#f5c66d' : '#f2b544';
    const match = q && a.toLowerCase().includes(q);
    const cls = `gnode ${G.highlight.has(a) || match ? 'hl' : ''} ${(G.highlight.size && !G.highlight.has(a)) || (q && !match) ? 'dim' : ''}`;
    out += `<g class="${cls}" data-node="${esc(a)}" role="button" tabindex="0" aria-label="Open wallet ${esc(a)}${n.flagged ? ', flagged' : ''}" style="cursor:pointer" transform="translate(${n.x},${n.y})"><circle r="${a === G.seed ? 18 : 13}" fill="${fill}" stroke="${stroke}"></circle><text y="30" text-anchor="middle">${esc(short(a))}</text>${n.flagged ? '<text y="4" text-anchor="middle" style="font-weight:800">!</text>' : ''}</g>`; });
  vp.innerHTML = out; applyView(fit);
}
function applyView(fit) {
  if (fit) { const xs = [...G.nodes.values()].map(n => n.x), ys = [...G.nodes.values()].map(n => n.y); const w = $('graphWrap').clientWidth, h = $('graphWrap').clientHeight;
    const minx = Math.min(...xs) - 60, maxx = Math.max(...xs) + 60, miny = Math.min(...ys) - 60, maxy = Math.max(...ys) + 60;
    const k = Math.min(1.6, w / (maxx - minx || 1), h / (maxy - miny || 1)); G.view = {k, x: w / 2 - k * (minx + maxx) / 2, y: h / 2 - k * (miny + maxy) / 2}; }
  $('gViewport').setAttribute('transform', `translate(${G.view.x},${G.view.y}) scale(${G.view.k})`);
}
(function graphInteractions() {
  const svg = $('graphSvg'); let drag = null;
  svg.addEventListener('wheel', e => { e.preventDefault(); const f = e.deltaY < 0 ? 1.15 : 1 / 1.15; const r = svg.getBoundingClientRect(); const mx = e.clientX - r.left, my = e.clientY - r.top;
    G.view.x = mx - f * (mx - G.view.x); G.view.y = my - f * (my - G.view.y); G.view.k *= f; applyView(false); }, {passive: false});
  svg.addEventListener('mousedown', e => { if (!e.target.closest('[data-node]')) drag = {x: e.clientX - G.view.x, y: e.clientY - G.view.y}; });
  window.addEventListener('mousemove', e => { if (drag) { G.view.x = e.clientX - drag.x; G.view.y = e.clientY - drag.y; applyView(false); } });
  window.addEventListener('mouseup', () => drag = null);
  const activate = e => {
    const edge = e.target.closest('[data-edge]');
    if (edge) { e.preventDefault(); return selectEdge(Number(edge.dataset.edge)); }
    const gap = e.target.closest('[data-gap]');
    if (gap) { e.preventDefault(); return selectTraceGap(gap.dataset.gap); }
    const node = e.target.closest('[data-node]');
    if (node) selectNode(node.dataset.node);
  };
  svg.addEventListener('click', activate);
  svg.addEventListener('keydown', e => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    if (e.target.closest('[data-edge],[data-gap],[data-node]')) { e.preventDefault(); activate(e); }
  });
})();
function selectEdge(index) {
  const e = G.edges[index]; if (!e) return;
  const p = $('nodePanel'); p.classList.remove('hidden');
  const sourceUrl = /^https?:\/\//i.test(e.source_url || '') ? `<a href="${esc(e.source_url)}" target="_blank" rel="noopener noreferrer">${esc(e.source || 'Source')}</a>` : esc(e.source || 'Unknown');
  p.innerHTML = `<b>Observed transaction evidence</b><p>${esc(e.from)} → ${esc(e.to)}</p>` +
    table(['Field', 'Evidence'], [
      ['Transaction', txLink(G.network, e.tx_hash)], ['Block', esc(String(e.block ?? e.block_number ?? 'Unverified'))],
      ['Time', esc(fmtTime(e.timestamp))], ['Amount', esc(String(e.amount ?? 'Unverified') + ' ' + String(e.asset || ''))],
      ['Source', sourceUrl], ['Retrieved', esc(fmtTime(e.retrieved_at))]
    ]) + '<p class="hint">This edge represents a retrieved transfer. It does not establish address ownership or control.</p>';
}
function selectTraceGap(address) {
  const gap = G.gaps.find(g => g.address === address); if (!gap) return;
  const p = $('nodePanel'); p.classList.remove('hidden');
  const sourceUrl = gap.source_url ? `<a href="${esc(gap.source_url)}" target="_blank" rel="noopener noreferrer">${esc(gap.source || 'Provider source')}</a>` : esc(gap.source || 'Unknown');
  p.innerHTML = `<b>Unresolved trace continuation</b><p class="mono">${esc(address)}</p><p>${esc(gap.reason)}</p>` +
    table(['Coverage', 'Source', 'Last retrieved'], [[esc(gap.coverage), sourceUrl, esc(fmtTime(gap.retrieved_at))]]) +
    '<p class="hint">Dashed marker only: no destination address, transaction hash, or fund movement is asserted.</p>';
}
function selectNode(a) {
  const n = G.nodes.get(a); G.selected = a; const p = $('nodePanel'); p.classList.remove('hidden');
  const inE = G.edges.filter(e => e.to === a).length, outE = G.edges.filter(e => e.from === a).length;
  p.innerHTML = `<b class="mono">${esc(a)}</b><p>Hop ${n.hop} · in ${inE} / out ${outE}${n.history_complete === false ? ' · partial history' : ''}</p>
    <p><span class="${sancClass(n.sanctions)}">${esc(n.sanctions || '—')}</span> ${codeBadge(n.code)}</p>${n.code ? `<p class="hint">${esc(n.code.meaning)}</p>` : ''}${(n.labels || []).map(l => `<div class="ind">${esc(l.label)}<br><span class="hint">${esc(l.classification)} · ${esc(l.source)}</span></div>`).join('')}
    ${n.error ? `<div class="message error">${esc(n.error)}</div>` : ''}
    <div class="formrow mt"><button class="btn secondary" data-gact="expand">Expand</button><button class="btn secondary" data-gact="collapse">Collapse</button><button class="btn secondary" data-gact="path">Path from seed</button><button class="btn secondary" data-gact="clear">Clear highlight</button><button class="btn secondary" data-investigate="${esc(a)}" data-net="${esc(G.network)}">Investigate wallet</button><button class="btn secondary" data-gact="watch">Watch</button><button class="btn secondary" data-gact="close">Close</button></div>`;
}
$('nodePanel').addEventListener('click', async e => {
  const act = e.target.closest('[data-gact]')?.dataset.gact; if (!act) return; const a = G.selected;
  if (act === 'close') return $('nodePanel').classList.add('hidden');
  if (act === 'clear') { G.highlight = new Set(); return renderGraph(false); }
  if (act === 'watch') return addToWatch(G.network, a, 'watch');
  if (act === 'path') return highlightPath(shortestPath(G.seed, a));
  if (act === 'collapse') { const remove = new Set(); let changed = true;
    while (changed) { changed = false; G.nodes.forEach((n, k) => { if (k !== a && k !== G.seed && !remove.has(k) && (n.parent === a || remove.has(n.parent))) { remove.add(k); changed = true; } }); }
    remove.forEach(k => G.nodes.delete(k)); G.edges = G.edges.filter(e => !remove.has(e.from) && !remove.has(e.to)); renderGraph(false); return notify(`Collapsed ${remove.size} node(s)`); }
  if (act === 'expand') {
    notify('Expanding one hop from ' + short(a) + '…');
    try { const t = await api('/api/v1/intel/trace', {method: 'POST', body: JSON.stringify({network: G.network, seed: a, direction: G.direction, max_hops: 1, max_addresses: 1})});
      mergeTrace(t, a); renderGraph(false); renderTraceTables({...G.trace, edges: G.edges}); notify(`Added ${t.nodes.length - 1} counterparties`, 'success'); }
    catch (err) { notify(err.message, 'error'); }
  }
});
function shortestPath(from, to) {
  const adj = new Map(); G.edges.forEach(e => { (adj.get(e.from) || adj.set(e.from, []).get(e.from)).push(e.to); (adj.get(e.to) || adj.set(e.to, []).get(e.to)).push(e.from); });
  const prev = new Map([[from, null]]), q = [from];
  while (q.length) { const a = q.shift(); if (a === to) break; for (const b of adj.get(a) || []) if (!prev.has(b)) { prev.set(b, a); q.push(b); } }
  if (!prev.has(to)) return null; const path = []; for (let x = to; x != null; x = prev.get(x)) path.unshift(x); return path;
}
function highlightPath(path) { G.highlight = new Set(path || []); renderGraph(false); if (!path) notify('No path between these nodes in the current graph', 'error'); }
['gAsset', 'gMin', 'gHop', 'gSearch'].forEach(id => $(id).addEventListener('input', () => G.seed && renderGraph(false)));
$('gFit').addEventListener('click', () => G.seed && renderGraph(true));
$('gJson').addEventListener('click', () => G.seed && download('amlpro-graph.json', JSON.stringify({network: G.network, seed: G.seed, nodes: [...G.nodes.values()], edges: G.edges, fund_flow: G.trace?.fund_flow, finding_reviews: globalThis.findingReview?.exported(), exported_at: new Date().toISOString()}, null, 2), 'application/json', 'investigation_graph'));
$('gPng').addEventListener('click', () => {
  if (!G.seed) return; const svg = $('graphSvg').cloneNode(true); const w = $('graphWrap').clientWidth, h = $('graphWrap').clientHeight;
  svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg'); svg.setAttribute('width', w); svg.setAttribute('height', h);
  const style = document.createElementNS('http://www.w3.org/2000/svg', 'style');
  style.textContent = '.gedge{stroke:#a07a40;stroke-width:1.4;fill:none}.gnode text{fill:#dcecff;font:10px sans-serif}.gnode circle{stroke-width:2}.hl circle,.gedge.hl{stroke:#ffd166}.dim{opacity:.18}';
  svg.insertBefore(style, svg.firstChild);
  const img = new Image(); img.onload = () => { const c = document.createElement('canvas'); c.width = w; c.height = h; const ctx = c.getContext('2d'); ctx.fillStyle = '#0d0b07'; ctx.fillRect(0, 0, w, h); ctx.drawImage(img, 0, 0);
    c.toBlob(b => { if (b) downloadBlob(b, 'amlpro-graph.png', 'investigation_graph'); }); };
  img.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(new XMLSerializer().serializeToString(svg))));
});
$('gSave').addEventListener('click', async () => {
  if (!G.seed) return; const title = prompt('Save graph as investigation', `Fund flow ${netName(G.network)} ${short(G.seed)}`); if (!title) return;
  try { const r = await api('/api/v1/workspace/investigations', {method: 'POST', body: JSON.stringify({title, network: G.network, address: G.seed,
    graph: {nodes: [...G.nodes.values()], edges: G.edges, direction: G.direction}, snapshot: {trace_summary: G.trace?.summary, exposures: G.trace?.exposures, destinations: G.trace?.destinations}})});
    notify('Saved as ' + r.id, 'success'); } catch (e) { notify(e.message, 'error'); }
});
function loadGraph(network, graph) {
  G.network = network; G.nodes = new Map(graph.nodes.map(n => [n.address, n])); G.edges = graph.edges; G.direction = graph.direction || 'forward';
  G.seed = (graph.nodes.find(n => n.role === 'seed') || graph.nodes[0]).address; G.highlight = new Set();
  location.hash = '#graph'; setTimeout(() => { renderGraph(true); renderTraceTables({network, seed: G.seed, direction: G.direction, exposures: [], summary: {addresses: G.nodes.size, transfers: G.edges.length, expanded: '-', truncated: '-', sanctions_dataset: true}, errors: [], limitations: ['Loaded from a saved investigation snapshot.'], generated_at: null}); }, 50);
  globalThis.chainCheck?.mark(G.edges, network).then(r => { if (r.changed && G.edges === graph.edges) { renderGraph(false);
    msg($('traceMessage'), 'Not where they were read any more: ' + G.edges.filter(x => x.chain_check).map(x => short(x.tx_hash) + ' (' + globalThis.chainCheck.say(x.chain_check) + ')').join(', ') + '.', 'error'); } })
    .catch(() => notify('Whether the newest transfers of this trace are still on the chain could not be checked.', 'error'));
}

// ------------------------------------------------------------------ cross-chain
$('ccForm').addEventListener('submit', async e => {
  e.preventDefault(); msg($('ccMessage'), 'Retrieving both transactions…', ''); $('ccResult').innerHTML = '';
  try { const r = await api('/api/v1/intel/crosschain', {method: 'POST', body: JSON.stringify({source_network: $('ccSrcNet').value, source_tx: $('ccSrcTx').value.trim(), dest_network: $('ccDstNet').value, dest_tx: $('ccDstTx').value.trim()})});
    $('ccMessage').classList.add('hidden');
    $('ccResult').innerHTML = `<p><b>Correlation confidence:</b> <span class="badge ${r.correlation_confidence === 'High' ? 'b-ok' : r.correlation_confidence === 'Insufficient evidence' ? 'b-Insufficient' : 'b-warn'}">${esc(r.correlation_confidence)}</span></p>` +
      (r.basis === 'message ID' ? '<p><span class="badge b-ok">Matched by message ID</span></p>' : '<p class="hint">No matching message ID. This is a correlation, not a confirmed link.</p>') +
      (r.rationale ? `<p>${esc(r.rationale)}</p>` : '') +
      ((r.assets || []).length ? `<h4>Assets</h4><div class="tablewrap">${table(['Side', 'Asset identity', 'Contract'], r.assets.map(a => [esc(a.side), esc(a.identity), a.contract ? `<span class="mono" title="${esc(a.contract)}">${esc(short(a.contract))}</span>` : '—']))}</div>` : '') +
      `<div class="tablewrap">${table(['Check', 'Result', 'Detail'], r.checks.map(c => [esc(c.check), esc(c.result), esc(typeof c.detail === 'string' ? c.detail : JSON.stringify(c.detail))]))}</div>` +
      `<h4>Supporting evidence</h4>` + ((r.evidence || []).length ? `<div class="tablewrap">${table(['Evidence', 'Strength', 'Detail', 'Source'], r.evidence.map(e => [esc(e.type.replace(/_/g, ' ')), esc(e.strength), esc(e.detail), esc((e.sources || []).join(' '))]))}</div>` : '<p class="hint">None.</p>') +
      `<h4>Counter-evidence</h4>` + ((r.counter_evidence || []).length ? `<div class="tablewrap">${table(['Counter-evidence', 'Severity', 'Detail'], r.counter_evidence.map(c => [esc(c.type.replace(/_/g, ' ')), `<span class="badge ${c.severity === 'hard' ? 'b-bad' : 'b-warn'}">${esc(c.severity)}</span>`, esc(c.detail)]))}</div>` : '<p class="hint">None found.</p>') +
      `<p class="hint">${esc(r.rule)} ${esc(r.limitations)}</p>`; }
  catch (err) { msg($('ccMessage'), err.message, 'error'); }
});

// ------------------------------------------------------------------ watchlist
async function loadWatchlist() {
  const d = await api('/api/v1/workspace/watchlist');
  $('wlTable').innerHTML = table(['Network', 'Address', 'Type', 'Note', 'Last screening', 'Screened at', ''], d.items.map(i => [esc(netName(i.network)), addrLink(i.network, i.address, i.address),
    esc(i.kind), esc(i.note), `<span class="${sancClass(i.last_result)}">${i.alert ? '⚠ ' : ''}${esc(i.last_result || '—')}</span>`, esc(fmtTime(i.last_screened_at)), `<button class="btn secondary" type="button" data-handoff-pick="${esc(i.address)}" data-kind="wallet" data-net="${esc(i.network)}">Use on other pages</button> ` + (i.kind === 'watch' ? `<button class="btn secondary" type="button" data-wlrules="${esc(i.id)}" data-addr="${esc(i.address)}">Monitoring rules</button> ` : '') + `<button class="btn secondary" type="button" data-wlremove="${esc(i.id)}">Remove</button>`]));
}
$('wlTable').addEventListener('click', async e => { const b = e.target.closest('[data-wlremove]'); if (!b) return; await api('/api/v1/workspace/watchlist/' + b.dataset.wlremove, {method: 'DELETE'}).catch(err => notify(err.message, 'error')); loadWatchlist(); });
$('wlForm').addEventListener('submit', async e => { e.preventDefault();
  try { await api('/api/v1/workspace/watchlist', {method: 'POST', body: JSON.stringify({network: $('wlNetwork').value, address: $('wlAddress').value.trim(), note: $('wlNote').value, kind: $('wlKind').value})});
    $('wlForm').reset(); fillNetworkSelect('wlNetwork'); loadWatchlist(); } catch (err) { msg($('wlMessage'), err.message, 'error'); } });
$('wlRescreen').addEventListener('click', async () => { const r = await api('/api/v1/workspace/watchlist/rescreen', {method: 'POST'}).catch(e => notify(e.message, 'error')); if (r) { notify(`${r.screened} screened · ${r.alerts} alerts · ${r.changed.length} changed`, r.alerts ? 'error' : 'success'); loadWatchlist(); } });

// ------------------------------------------------------------------ saved investigations
function pendingInvestigationDeletionHtml(investigation) {
  if (!investigation || !investigation.deletion_requested_at) return '';
  return '<p class="notice" role="status"><b>Deletion request pending</b> · requested ' +
    esc(fmtTime(investigation.deletion_requested_at)) +
    '. This investigation remains available; no records or files have been physically deleted.</p>';
}
function investigationDeletionButton(investigation) {
  return investigation && investigation.deletion_requested_at
    ? '<button class="btn secondary" type="button" disabled aria-disabled="true">Deletion request pending</button>'
    : '<button class="btn secondary" type="button" data-invact="delete" data-id="' + esc(investigation.id) + '">Delete</button>';
}
function savedInvestigationDetailHtml(i) {
  const snap = i.snapshot || {};
  return '<h3>' + esc(i.title) + ' <span class="badge ' + (i.snapshot_integrity === 'intact' ? 'b-ok' : 'b-bad') +
    '">snapshot ' + esc(i.snapshot_integrity) + '</span></h3>' +
    pendingInvestigationDeletionHtml(i) +
    '<p class="hint mono">SHA-256 ' + esc(i.snapshot_sha256) + '</p>' +
    (snap.risk ? '<p>Risk at save: <span class="' + badgeClass(snap.risk.band) + '">' + esc(snap.risk.band) +
      '</span> · Sanctions: ' + esc(snap.sanctions?.classification) + ' · Retrieved ' + esc(fmtTime(snap.generated_at)) + '</p>' : '') +
    '<textarea class="field" id="invNotes" rows="5" style="width:100%">' + esc(i.notes) + '</textarea>' +
    '<div class="formrow mt"><button class="btn" type="button" data-invact="save" data-id="' + esc(i.id) + '">Save notes</button>' +
    (i.address ? '<button class="btn secondary" type="button" data-investigate="' + esc(i.address) + '" data-net="' + esc(i.network) + '">Re-run investigation</button>' : '') +
    ((i.graph || {}).nodes?.length ? '<button class="btn secondary" type="button" data-invact="graph" data-id="' + esc(i.id) + '">Open graph</button>' : '') +
    ((i.graph || {}).nodes?.length ? '<a class="btn secondary" href="/api/v1/workspace/investigations/' + encodeURIComponent(i.id) + '/export?format=graphml" download>Download GraphML</a>' +
      '<a class="btn secondary" href="/api/v1/workspace/investigations/' + encodeURIComponent(i.id) + '/export?format=html" download>Download offline graph</a>' +
      '<button class="btn secondary" type="button" data-inv-analytics="' + esc(i.id) + '">Connections over time</button>' : '') +
    '<button class="btn secondary" type="button" data-invshare="' + esc(i.id) + '" data-title="' + esc(i.title) + '">Share…</button>' +
    '<button class="btn secondary" type="button" data-invact="json" data-id="' + esc(i.id) + '">Download JSON</button>' +
    investigationDeletionButton(i) + '</div>';
}
function applySavedInvestigationDeletionResponse(detail, response) {
  if (!response || response.status !== 'deletion_requested' || response.physical_deletion !== false ||
      !response.investigation || !response.investigation.deletion_requested_at) return false;
  detail.classList.remove('hidden');
  detail.invData = response.investigation;
  detail.innerHTML = savedInvestigationDetailHtml(response.investigation);
  return true;
}

async function loadInvestigations() {
  const q = $('invSearch').value.trim(); const d = await api('/api/v1/workspace/investigations' + (q ? '?q=' + encodeURIComponent(q) : ''));
  $('invTable').innerHTML = table(['Reference', 'Title', 'Network', 'Address', 'Updated', ''], d.items.map(i => [`<span class="mono">${esc(i.id)}</span>`, esc(i.title), esc(netName(i.network)), i.address ? addrLink(i.network, i.address) : '—', esc(fmtTime(i.updated_at)), `<button class="btn secondary" type="button" data-invopen="${esc(i.id)}">Open</button>`]));
}
$('invSearch').addEventListener('input', () => loadInvestigations().catch(e => loadFailed('investigations', e)));
$('invTable').addEventListener('click', async e => {
  const b = e.target.closest('[data-invopen]'); if (!b) return;
  const i = await api('/api/v1/workspace/investigations/' + b.dataset.invopen);
  $('invDetail').classList.remove('hidden');
  $('invDetail').innerHTML = savedInvestigationDetailHtml(i);
  $('invDetail').dataset.current = JSON.stringify({id: i.id, network: i.network, graph: i.graph});
  $('invDetail').invData = i;
});
$('invDetail').addEventListener('click', async e => {
  const b = e.target.closest('[data-invact]'); if (!b) return; const i = $('invDetail').invData;
  try {
    if (b.dataset.invact === 'save') { await api('/api/v1/workspace/investigations/' + i.id, {method: 'PATCH', body: JSON.stringify({notes: $('invNotes').value})}); notify('Notes saved', 'success'); }
    if (b.dataset.invact === 'graph') { if (i.graph.kind === 'canvas') openCanvasFromInvestigation(i); else loadGraph(i.network, i.graph); }
    if (b.dataset.invact === 'json') download(i.id + '.json', JSON.stringify(i, null, 2), 'application/json', 'investigation_snapshot');
    if (b.dataset.invact === 'delete' && confirm('Request deletion of this saved investigation?')) {
      const response = await api('/api/v1/workspace/investigations/' + i.id, {method: 'DELETE'});
      if (applySavedInvestigationDeletionResponse($('invDetail'), response)) {
        notify('Deletion request recorded. This investigation remains available while the request is pending.', 'success');
        loadInvestigations();
        return;
      }
      $('invDetail').classList.add('hidden'); loadInvestigations();
    }
  } catch (err) { notify(err.message, 'error'); }
});

// ------------------------------------------------------------------ labels
async function loadLabels() {
  const q = $('lbQuery').value.trim(); const d = await api('/api/v1/labels?limit=200' + (q ? '&q=' + encodeURIComponent(q) : ''));
  $('lbTable').innerHTML = table(['Network', 'Address', 'Label', 'Entity', 'Category', 'Classification', 'Status', 'Source', 'Confidence', 'Reviewed', ''], d.items.map(l => [esc(netName(l.network)), addrLink(l.network, l.address), esc(l.label), esc(l.entity || '—'), esc(l.category), esc(l.classification),
    `<span class="tag ${l.review_status === 'approved' ? 'live' : 'plan'}">${esc(l.review_status || 'approved')}</span>`,
    l.source_url ? `<a class="link" href="${esc(l.source_url)}" target="_blank" rel="noopener">${esc(l.source)}</a>` : esc(l.source), esc(l.confidence), esc(fmtTime(l.last_reviewed || l.retrieved_at)),
    `<button class="btn secondary" type="button" data-lbhist="${esc(l.id)}">History</button>`]));
}
$('lbSearchForm').addEventListener('submit', e => { e.preventDefault(); loadLabels().catch(err => notify(err.message, 'error')); });
$('lbForm').addEventListener('submit', async e => { e.preventDefault();
  try { await api('/api/v1/labels', {method: 'POST', body: JSON.stringify({network: $('lbNetwork').value, address: $('lbAddress').value.trim(), label: $('lbLabel').value, category: $('lbCategory').value,
      classification: $('lbClass').value, source: $('lbSource').value, source_url: $('lbUrl').value, evidence_reference: $('lbEvidence').value, confidence: $('lbConf').value,
      entity: $('lbEntity').value, relationship: $('lbRel').value, first_identified: $('lbFirst').value || null, effective_date: $('lbEff').value || null, analyst_notes: $('lbNotes').value})});
    msg($('lbMessage'), 'Record saved' + (signedInUser.role !== 'super_admin' && $('lbClass').value !== 'USER-ADDED NOTE' ? ' and sent to the Super Admin for review. It is not used for risk until approved.' : '.'), 'success'); loadLabels(); } catch (err) { msg($('lbMessage'), err.message, 'error'); } });
$('lbImport').addEventListener('click', async () => { const f = $('lbFile').files[0]; if (!f) return; const fd = new FormData(); fd.append('file', f);
  try { const r = await api('/api/v1/labels/import', {method: 'POST', body: fd}); msg($('lbImportMsg'), `Imported ${r.imported} labels; ${r.errors.length} rows rejected` + (r.errors.length ? ': ' + r.errors.slice(0, 5).map(x => `row ${x.row}: ${x.error}`).join('; ') : ''), r.errors.length ? 'error' : 'success'); loadLabels(); }
  catch (err) { msg($('lbImportMsg'), err.message, 'error'); } });

// ------------------------------------------------------------------ network centre
const sourcesHtml = list => {   // two names at once, a longer list folded: 40 networks with every source open made a page of 6,000 pixels
  const links = (list || []).filter(s => s && /^https?:\/\//i.test(s.url || '')).map(s => `<a class="link" href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.name || 'Source')}</a>`);
  return links.length > 2 ? `<details><summary>${links.length} sources</summary>${links.join('<br>')}</details>` : links.join('<br>');
};
function renderNetworkCentre(d, contractMap, contractState) {
  const live = d.networks.filter(n => n.runtime_status === 'LIVE').length;
  const known = [...d.networks];
  const ids = new Set(known.map(n => n.id));
  (d.disabled || []).forEach(n => {
    if (ids.has(n.id)) return;
    ids.add(n.id);
    known.push({...n, symbol: '—', family: 'Unknown', implementation_status: 'Unknown',
      runtime_status: 'DISABLED', capabilities: [], sources: [], health: null, limitations: n.reason});
  });
  for (const row of contractMap?.values?.() || []) {
    if (ids.has(row.network)) continue;
    ids.add(row.network);
    known.push({id: row.network, name: row.network, symbol: '—', family: 'Unknown',
      implementation_status: 'Unknown', runtime_status: 'UNVERIFIED', capabilities: row.declared_capabilities || [],
      sources: [], health: null, limitations: 'Network metadata and live checks are unavailable from the current network registry response.'});
  }
  const structuralEvidence = contractState === 'available'
    ? `${contractMap.size} network contract record(s) · runtime structural inspection only`
    : contractState === 'loading' ? 'Adapter contract inspection is loading'
      : 'Adapter contract inspection unavailable';
  $('ncCaption').textContent = `${known.length} registered networks · ${live} LIVE at latest real source check · ${structuralEvidence}`;
  const sb = s => `<span class="badge ${s === 'LIVE' ? 'b-ok' : s === 'OFFLINE' || s === 'DEGRADED' ? 'b-bad' : 'b-warn'}">${esc(s)}</span>`;
  $('ncTable').innerHTML = table(['Network', 'Default setting', 'Family', 'Implementation', 'Live status', 'Latest block', 'Last check', 'Latency', 'Capabilities', 'Sources', 'Notes'], known.map(n => {
    const h = n.health || {}, contract = contractMap?.get(n.id) || null;
    const capabilities = window.AMLProNetworkCapabilities
      ? window.AMLProNetworkCapabilities.matrixHtml(n, contract, contractState)
      : esc((n.capabilities || []).join(', '));
    return [`<b>${esc(n.name)}</b><br><span class="hint">${esc(n.symbol)}</span>`,
      contract?.default_enabled === false ? 'Disabled by default' : contract?.default_enabled === true ? 'Enabled by default' : 'Unknown',
      esc(n.family || 'Unknown'), esc(n.implementation_status || 'Unknown'), sb(n.runtime_status || 'UNVERIFIED'),
      esc(h.latest_block || '—'), esc(fmtTime(h.checked_at)), h.latency_ms ? h.latency_ms + ' ms' : '—',
      capabilities, sourcesHtml(n.sources) || 'Source metadata unavailable',
      esc([n.requires_key ? `${n.requires_key.capability} needs key/configuration` : '', n.limitations || '', h.checks ? Object.entries(h.checks).filter(([, v]) => v !== 'ok').map(([k, v]) => k + ': ' + v).join('; ') : ''].filter(Boolean).join(' · ') || '—')];
  }));
}
async function loadNetworks() {
  const d = await api('/api/v1/chains');
  const emptyContractMap = new Map();
  renderNetworkCentre(d, emptyContractMap, 'loading');
  try {
    const result = await api('/api/v1/chains/capability-contracts');
    if (result?.evidence_kind !== 'adapter_contract' || result?.verification !== 'runtime_structural_inspection' ||
        !Array.isArray(result.networks) || !Number.isInteger(result.registered_network_count)) throw new Error('Contract response unavailable');
    const contractMap = new Map(result.networks.filter(row => row && typeof row.network === 'string').map(row => [row.network, row]));
    renderNetworkCentre(d, contractMap, 'available');
  } catch {
    renderNetworkCentre(d, null, 'unavailable');
  }
}
$('ncCheck').addEventListener('click', async () => { $('ncCheck').disabled = true; msg($('ncMessage'), 'Checking every enabled network against its real sources (a minute or two)…', '');
  try { const r = await api('/api/v1/chains/health/check', {method: 'POST'}); msg($('ncMessage'), `${r.items.filter(i => i.status === 'LIVE').length} of ${r.items.length} networks LIVE`, 'success'); loadNetworks(); }
  catch (err) { msg($('ncMessage'), err.message, 'error'); } finally { $('ncCheck').disabled = false; } });

// ------------------------------------------------------------------ sanctions
async function loadSanctions() {
  const [s, ch] = await Promise.all([api('/api/v1/intel/sanctions/status'), api('/api/v1/intel/sanctions/changes?limit=100')]); const l = s.last_successful_update;
  $('snKv').innerHTML = [['Source', s.source], ['Active addresses', s.active_addresses], ['OFAC publish date', l?.publish_date || '—'], ['Last update', l ? fmtTime(l.retrieved_at) : 'Never'], ['Status', l ? (s.stale ? 'STALE (>7 days)' : 'Current') : 'Not loaded'], ['File SHA-256', l ? short(l.sha256) : '—']]
    .map(([k, v]) => `<div><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('') + `<div style="grid-column:1/-1"><small>Other lists</small><b style="font-weight:400">${esc(s.other_lists)}</b></div>`;
  $('snVersions').innerHTML = table(['Retrieved', 'Status', 'Published', 'Addresses', 'Added', 'Removed', 'Amended', 'Error'], s.versions.map(v => [esc(fmtTime(v.retrieved_at)), `<span class="badge ${v.status === 'success' ? 'b-ok' : 'b-bad'}">${esc(v.status)}</span>`, esc(v.publish_date || '—'), esc(v.address_count ?? '—'), v.added, v.removed, v.amended, esc(v.error || '')]));
  $('snChanges').innerHTML = table(['Change', 'Address', 'Code', 'Entity'], ch.items.map(c => [esc(c.change), `<span class="mono">${esc(short(c.address))}</span>`, esc(c.currency_code), esc(c.entity_name)]));
}
$('snUpdate').addEventListener('click', async () => { $('snUpdate').disabled = true; msg($('snMessage'), 'Downloading the OFAC SDN list…', '');
  try { const r = await api('/api/v1/intel/sanctions/update', {method: 'POST'}); msg($('snMessage'), `Updated: ${r.addresses} addresses (+${r.added} / -${r.removed} / ~${r.amended}). Watchlist re-screened.`, 'success'); loadSanctions(); }
  catch (err) { msg($('snMessage'), err.message, 'error'); } finally { $('snUpdate').disabled = false; } });
$('snUpload').addEventListener('click', async () => { const f = $('snFile').files[0]; if (!f) return notify('Choose the SDN.XML file first', 'error'); const fd = new FormData(); fd.append('file', f);
  try { const r = await api('/api/v1/intel/sanctions/update', {method: 'POST', body: fd}); msg($('snMessage'), `Imported ${r.addresses} addresses from file (+${r.added} / -${r.removed} / ~${r.amended})`, 'success'); loadSanctions(); }
  catch (err) { msg($('snMessage'), err.message, 'error'); } });
$('snScreenForm').addEventListener('submit', async e => { e.preventDefault();
  try { const r = await api(`/api/v1/intel/sanctions/screen/${$('snNetwork').value}/${encodeURIComponent($('snAddress').value.trim())}`);
    msg($('snAddressResult'), `${r.classification}${r.dataset_available ? '' : ' — WARNING: no sanctions dataset loaded'}` + (r.confirmed.concat(r.potential).map(m => `\n${m.entity_name} (${m.programs.join(', ')})`).join('')) + (r.note ? '\n' + r.note : ''), /Confirmed|Potential/.test(r.classification) ? 'error' : 'success'); }
  catch (err) { msg($('snAddressResult'), err.message, 'error'); } });

// ------------------------------------------------------------------ data transparency
async function loadDataSources() {
  $('dsHealth').innerHTML = '<p class="notice">Loading latest recorded network checks…</p>';
  try {
    const health = await api('/api/v1/chains/health');
    $('dsHealth').innerHTML = window.AMLProSourceHealth.render(health.items);
  } catch (_error) {
    $('dsHealth').innerHTML = '<p class="notice">Network source health is unavailable right now, so no network is confirmed working. Open this page again to retry.</p>';
  }
  const d = await api('/api/v1/intel/data-sources');
  $('dsTable').innerHTML = table(['Source', 'Category', 'Network', 'Type', 'Terms / licence', 'Coverage', 'Update frequency', 'Last update', 'Status'], d.items.map(s => [s.url ? `<a class="link" href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>` : esc(s.name), esc(s.category), esc(s.network), esc(s.type),
    s.terms && /^https?:/.test(s.terms) ? `<a class="link" href="${esc(s.terms)}" target="_blank" rel="noopener">terms</a>` : esc(s.terms || '—'), esc(s.coverage || s.notes || '—'), esc(s.update_frequency), esc(fmtTime(s.last_update)), esc(s.status)]));
  if ($('dsDatasets') && d.datasets) $('dsDatasets').innerHTML = datasetStatsHtml(d.datasets);
  $('dsMethod').textContent = `${d.statement} Methodology: risk ${d.methodology.risk}, behaviour ${d.methodology.behaviour}. Documents: ${d.methodology.documents.join(', ')}.`;
}


// Owner order 2026-12-19: MBAL import figures on the Data transparency page.
function datasetStatsHtml(ds) {
  const m = ds.mbal || {}, n = v => v === null || v === undefined ? '—' : Number(v).toLocaleString('en-IN');
  const net = Object.entries(m.per_network_verified || {}).map(([k, v]) => [esc(k), n((m.by_network || {})[k]), n(v.records), n(v.unique_addresses), n(v.already_labelled_elsewhere)]);
  const cats = Object.entries(m.by_category || {}).map(([k, v]) => [esc(k), n(v)]);
  return `<p><b>MBAL (10 million labelled addresses)</b> · status: ${esc(m.status || 'not started')}${m.verified ? ' · verified ' + esc(fmtTime(m.verified_at)) : ''}</p>` +
    table(['Figure', 'Count'], [['Total imported records (rows read)', n(m.total_imported_records)], ['Stored label records', n(m.stored_records)],
      ['Unique valid crypto addresses', n(m.unique_valid_addresses)], ['Duplicate records (stored once)', n(m.duplicate_records)],
      ['Quarantined addresses (invalid or damaged)', n(m.quarantined_addresses)], ['Addresses also labelled by another source', n(m.overlap_with_existing_labels)],
      ['Total production database size', ds.database_bytes ? (ds.database_bytes / 1048576).toFixed(0) + ' MB' : '—']]) +
    (m.quarantine_reasons && Object.keys(m.quarantine_reasons).length ? '<p class="hint">Quarantine reasons: ' + Object.entries(m.quarantine_reasons).map(([k, v]) => `${esc(k)} (${n(v)})`).join('; ') + '</p>' : '') +
    (net.length ? '<h3 style="font-size:13px">By network</h3>' + table(['Network', 'Valid rows', 'Stored records', 'Unique addresses', 'Also labelled elsewhere'], net) : '') +
    (cats.length ? '<details><summary>By category (' + cats.length + ')</summary>' + table(['Category', 'Rows'], cats) + '</details>' : '') +
    `<p class="hint">${esc(m.licence || '')} The dataset's "sanctioned" category is unverified intelligence, never an official sanctions match.</p>`;
}

function contractInspectionText(data, proxy) {
  if (!data || typeof data !== 'object') return 'Contract metadata is unavailable.';
  const clean = (value, max = 160) => String(value == null || value === '' ? 'not supplied' : value).replace(/\s+/g, ' ').slice(0, max);
  const verified = data.provider_verified === true ? 'Provider reports verified ABI'
    : data.provider_verified === false ? 'Provider reports unverified ABI'
      : 'Provider verification status not supplied';
  const implementations = Array.isArray(data.implementations)
    ? data.implementations.slice(0, 10).map(x => clean(typeof x === 'string' ? x : JSON.stringify(x), 200)).join('; ') || 'not supplied'
    : 'not supplied';
  const functions = Array.isArray(data.abi)
    ? data.abi.filter(x => x && x.type === 'function').slice(0, 8)
      .map(x => clean(x.signature || x.name, 120)).join('; ') || 'no function entries returned'
    : 'ABI unavailable';
  const entries = Number.isSafeInteger(data.abi_entries) && data.abi_entries >= 0 ? data.abi_entries : 'unavailable';
  const creation = data.creation_evidence && typeof data.creation_evidence === 'object' ? data.creation_evidence : {};
  const creator = /^0x[0-9a-f]{40}$/i.test(creation.creator_address || '') ? creation.creator_address : 'not supplied';
  const creationHash = /^0x[0-9a-f]{64}$/i.test(creation.creation_transaction_hash || '')
    ? creation.creation_transaction_hash : 'not supplied';
  const proxyEvidence = proxy && proxy.is_contract === true
    ? [
      'On-chain standard proxy inspection: ' + (proxy.is_proxy ? clean(proxy.proxy_type) : 'no recognized standard proxy pattern detected') + '.',
      'Decoded standard slot addresses: ' + (proxy.slots && typeof proxy.slots === 'object'
        ? Object.entries(proxy.slots).slice(0, 6).map(([name, address]) => name + '=' + clean(address, 80)).join('; ')
        : 'not supplied') + '.',
      'On-chain evidence: ' + (Array.isArray(proxy.evidence) && proxy.evidence.length
        ? proxy.evidence.slice(0, 6).map(x => clean(x, 180)).join('; ')
        : 'no matching standard-slot evidence returned') + '.',
      'Proxy source: ' + clean(proxy.source) + '; retrieved: ' + clean(proxy.retrieved_at) + '.'
    ]
    : ['On-chain proxy inspection unavailable; no proxy conclusion is available.'];
  return [
    'Provider verification: ' + verified + '.',
    'Contract name: ' + clean(data.contract_name) + '. Compiler: ' + clean(data.compiler_version) + '.',
    'Provider proxy type: ' + clean(data.proxy_type) + '. Provider-listed implementation metadata: ' + implementations + '.',
    'ABI: ' + entries + ' entries' + (data.abi_truncated ? ' (truncated)' : '') + '. Functions shown: ' + functions + '.',
    'Source: ' + clean(data.verification_source || data.source) + '; retrieved: ' + clean(data.retrieved_at) + '.',
    'Provider-reported contract creator: ' + clean(creator) + '; creation transaction: ' + clean(creationHash)
      + '; source: ' + clean(creation.source) + '; source URL: ' + clean(creation.source_url)
      + '; retrieved: ' + clean(creation.retrieved_at) + '. Creator attribution is not beneficial ownership.',
    ...proxyEvidence,
    'Creator and creation transaction are provider-reported deployment metadata, may be absent, and do not establish beneficial ownership. Raw storage words and contract owner/admin role calls are not supplied or inferred.',
    clean(data.verification_note || 'Provider metadata is not an independent source-code audit.')
  ].join(' ');
}
// Chain text is shown with textContent only; control and direction-override characters are removed first.
function chainText(value, max = 160) {
  return String(value == null || value === '' ? 'unknown' : value)
    .replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]/g, ' ').replace(/\s+/g, ' ').slice(0, max);
}
function contractForensicsText(data) {
  if (!data || data.is_contract !== true) {
    return chainText(data && data.note ? data.note : 'Contract controls and history are unknown.', 300);
  }
  const list = value => Array.isArray(value) ? value : [];
  const t = value => chainText(value, 300);
  const proxy = data.proxy || {}, owner = data.owner || {}, history = data.history || {}, funding = data.deployer_funding || {};
  const sc = data.source_confidence || {};
  const lines = [t(data.disclaimer), '', 'SOURCE CONFIDENCE: ' + t(sc.label), ...list(sc.reasons).map(t), t(sc.limits),
    '', 'PRIVILEGED CONTROLS',
    'Proxy check: ' + t(proxy.status) + (proxy.type ? ' (' + t(proxy.type) + ')' : '') + '. Implementation: '
      + t(proxy.implementation) + '. Admin: ' + t(proxy.admin) + '.'];
  if (Array.isArray(proxy.facets)) lines.push('Diamond facets (' + t(proxy.facet_count) + '): ' + proxy.facets.slice(0, 12).map(f => t(f)).join(', ')
    + (proxy.facets_note ? '. ' + t(proxy.facets_note) : ''));
  const status = {found: 'FOUND', not_found: 'NOT FOUND (not ruled out)'};
  for (const row of list(data.controls)) {
    lines.push(t(row.label) + ': ' + (status[row.status] || 'UNKNOWN'));
    for (const f of list(row.functions).slice(0, 8)) {
      lines.push('  ' + t(f.signature) + ' · ' + t(f.role) + ' · ' + t(f.basis));
    }
    if (list(row.functions).length > 8) lines.push('  ' + (row.functions.length - 8) + ' more not shown.');
    if (row.status !== 'found') lines.push('  ' + t(row.note));
  }
  if (list(data.controls).some(row => row.status === 'found')) {
    lines.push('Found means the function exists. Who can call it was not checked.');
  }
  for (const a of list(data.analysed)) {
    lines.push('Checked ' + t(a.role) + ' ' + t(a.address) + ': ' + t(a.basis || 'nothing could be analysed')
      + (a.note ? '. ' + t(a.note) : ''));
  }
  const signals = data.restrictions;
  if (signals) {
    lines.push('', 'TOKEN TRANSFER RESTRICTION INDICATORS');
    if (signals.issuer_note) lines.push(t(signals.issuer_note));
    const shown = {found: 'INDICATOR', not_found: 'none in verified ABI', unknown: 'UNKNOWN'};
    for (const row of list(signals.rows)) {
      lines.push(t(row.label) + ': ' + (shown[row.status] || 'UNKNOWN'));
      if (list(row.functions).length) lines.push('  ' + list(row.functions).map(t).join(', '));
    }
    lines.push(t(signals.note), t(signals.simulation));
  }
  lines.push('', 'OWNERSHIP AND UPGRADE HISTORY',
    'Current owner(): ' + t(owner.address) + '. ' + t(owner.note),
    'History: ' + (history.state === 'complete' ? 'full history searched' : history.state === 'incomplete' ? 'INCOMPLETE' : 'UNAVAILABLE') + '.');
  const events = list(history.events);
  for (const e of events.slice(-30)) {
    lines.push('  ' + t(e.timestamp || 'time unknown') + ' · block ' + t(e.block) + ' · ' + t(e.event) + ' · '
      + (e.from ? t(e.from) + ' -> ' : '') + t(e.to) + ' · tx ' + t(e.tx_hash));
  }
  if (events.length > 30 || history.events_omitted) lines.push('  Older events are not shown.');
  if (!events.length) lines.push('  No events returned.');
  // S4.7: holders of AccessControl roles from RoleGranted/RoleRevoked, each checked with hasRole().
  const roles = data.role_holders;
  if (roles && typeof roles === 'object') {
    const roleState = {complete: 'full event history searched', incomplete: 'INCOMPLETE'}[roles.state] || 'UNAVAILABLE';
    lines.push('', 'ROLE HOLDERS (' + roleState + ')');
    const now = v => v === true ? 'holds it now' : v === false ? 'hasRole() says NO' : 'not checked';
    for (const role of list(roles.roles).slice(0, 30)) {
      lines.push('  ' + t(role.name || role.role) + ':' + (list(role.holders).length ? '' : ' no current holder in the events'));
      for (const h of list(role.holders).slice(0, 25)) {
        lines.push('    ' + t(h.address) + ' · since block ' + t(h.granted_block) + ' · ' + now(h.has_role_now) + ' · tx ' + t(h.granted_tx));
      }
      if (role.holders_omitted) lines.push('    ' + t(role.holders_omitted) + ' more not shown.');
    }
    for (const n of list(roles.notes)) lines.push('  ' + t(n));
    lines.push('  ' + t(roles.note));
  }
  const notes = new Set(list(history.coverage).filter(c => c.state !== 'complete').map(c => t(c.event) + ': ' + t(c.note)));
  for (const note of notes) lines.push('  ' + note);
  lines.push(t(history.note));
  const issuer = data.issuer_events;
  if (issuer) {
    lines.push('', 'ISSUER CONTROL EVENTS (' + t(issuer.token) + ', newest first): ' + (issuer.state === 'incomplete' ? 'INCOMPLETE' : 'UNAVAILABLE') + '.');
    for (const e of list(issuer.events)) {
      lines.push('  ' + t(e.timestamp || 'time unknown') + ' · block ' + t(e.block) + ' · ' + t(e.event)
        + (e.address ? ' · ' + t(e.address) : '') + (e.amount != null ? ' · ' + t(e.amount) + ' ' + t(issuer.token) : '') + ' · tx ' + t(e.tx_hash));
    }
    if (issuer.state === 'incomplete' && !list(issuer.events).length) lines.push('  No events in the blocks read.');
    if (issuer.omitted) lines.push('  ' + t(issuer.omitted) + ' more in this range are not listed.');
    lines.push(t(issuer.note));
  }
  lines.push('', 'DEPLOYER FUNDING',
    'Deployer: ' + t(funding.deployer) + '. Source: ' + t(funding.source) + '.', t(funding.note));
  for (const x of list(funding.transfers)) {
    const kind = {direct: 'direct', internal: 'inside a contract call', token: 'token'}[x.kind] || 'direct';
    const what = x.kind === 'token' ? (x.amount != null ? t(x.amount) : t(x.raw_amount) + ' raw units') + ' ' + t(x.token_symbol || 'token') + ' (' + t(x.token_contract) + ')'
      : t(x.value_wei) + ' wei';
    lines.push('  ' + kind + ' · from ' + t(x.from) + ' · ' + what + ' · ' + t(x.timestamp || 'time unknown') + ' · tx ' + t(x.tx_hash));
  }
  lines.push('', 'Retrieved: ' + t(data.retrieved_at) + ' from ' + t(data.source) + '.');
  return lines.join('\n');
}
function nftTimelineText(data) {
  const t = value => chainText(value, 300), list = value => Array.isArray(value) ? value : [];
  const owner = (data && data.owner) || {};
  const states = {complete: 'COMPLETE', incomplete: 'INCOMPLETE', not_applicable: 'NOT APPLICABLE'};
  const state = data && states[data.state] || 'UNAVAILABLE';
  const lines = ['Token ' + t(data && data.token_id) + ' · standard: ' + t(data && data.standard), 'Timeline: ' + state];
  if (state !== 'NOT APPLICABLE') lines.push('Current owner: ' + t(owner.address) + (owner.note ? '. ' + t(owner.note) : ''));
  if (data && data.events_omitted) lines.push('Older events are not shown.');
  const kinds = {mint: 'MINT', burn: 'BURN', transfer: 'Transfer'};
  for (const e of list(data && data.events)) {
    lines.push(t(e.timestamp || 'time unknown') + ' · block ' + t(e.block) + ' · ' + (kinds[e.kind] || 'Transfer') + ' · '
      + (e.kind === 'mint' ? 'new token' : t(e.from)) + ' -> ' + t(e.to) + (e.kind === 'burn' ? ' (burn address)' : '')
      + (e.batch && typeof e.batch === 'object' ? ' · batch event for IDs ' + t(e.batch.first_token_id) + '–' + t(e.batch.last_token_id) : '')
      + ' · tx ' + t(e.tx_hash));
  }
  const patterns = data && data.patterns;
  if (patterns) {
    lines.push('', 'WASH-TRADING INDICATORS (this token only)',
      'Transfers (without mint and burn): ' + t(patterns.transfers) + ' · owners seen: ' + t(patterns.owners_seen)
        + ' · received it more than once: ' + t(patterns.received_more_than_once)
        + (patterns.history_complete ? '' : ' (history incomplete: these counts may be too low)'));
    const contracts = patterns.contracts || {};
    const party = a => t(a) + (contracts[a] === true ? ' (contract)' : contracts[a] === false ? '' : ' (wallet or contract: unknown)');
    for (const row of list(patterns.rows)) {
      const found = row.status === 'found';
      lines.push(t(row.label) + ': ' + (found ? 'SEEN (' + t(row.count) + ')' : row.status === 'not_found' ? 'not seen' : 'UNKNOWN'));
      if (!found) continue;
      for (const e of list(row.examples)) lines.push('  ' + party(e.from) + ' -> ' + party(e.to) + ' · block ' + t(e.block) + ' · tx ' + t(e.tx_hash));
      lines.push('  Ordinary reasons: ' + t(row.ordinary_explanations));
    }
    lines.push(t(patterns.note), '');
  }
  lines.push(...list(data && data.notes).map(t));
  if (data && data.source) lines.push('Source: ' + t(data.source) + '; retrieved: ' + t(data.retrieved_at) + '.');
  return lines.join('\n');
}
function tokenHoldersText(data) {
  const t = value => chainText(value, 300), list = value => Array.isArray(value) ? value : [];
  const d = data || {}, token = d.token || {}, held = d.holders || {}, shares = d.concentration || {};
  const state = d.state === 'available' ? 'AVAILABLE' : d.state === 'not_applicable' ? 'NOT APPLICABLE' : 'UNKNOWN';
  const lines = ['SUPPLY AND HOLDERS · standard: ' + t(d.standard) + ' · concentration: ' + state];
  if (d.token) {
    lines.push('Token: ' + t(token.name) + ' (' + t(token.symbol) + ') · decimals: ' + t(token.decimals),
      'Total supply: ' + (token.total_supply != null ? t(token.total_supply)
        : token.total_supply_raw != null ? t(token.total_supply_raw) + ' base units' : 'unknown')
        + (token.supply_source ? ' · from ' + t(token.supply_source) : ''));
  }
  if (d.holders) {
    lines.push('Holder count: ' + t(held.count) + ' · listed: ' + t(held.listed) + (held.more ? ' (first page only)' : '')
      + (held.source ? ' · from ' + t(held.source) : ''));
    if (held.note) lines.push(t(held.note));
  }
  const share = value => value == null ? 'unknown' : t(value) + '%';
  for (const [key, label] of [['all', 'All holders'], ['without_burn_and_services', 'Without burn addresses and labelled services']]) {
    const row = shares[key];
    if (!row) continue;
    lines.push(label + ' · top 1: ' + share(row.top1) + ' · top 5: ' + share(row.top5) + ' · top 10: ' + share(row.top10));
    if (row.note) lines.push('  ' + t(row.note));
  }
  if (shares.method) lines.push(t(shares.method));
  if (list(held.top).length) lines.push('', 'LARGEST HOLDERS');
  list(held.top).forEach((h, i) => {
    const service = h.service;
    lines.push((i + 1) + '. ' + t(h.address) + ' · ' + t(h.amount != null ? h.amount : h.amount_raw + ' base units') + ' · ' + share(h.share),
      '   ' + (h.is_contract === true ? 'Contract' : h.is_contract === false ? 'Not a contract' : 'Wallet or contract: unknown')
        + (h.burn ? ' · BURN ADDRESS' : '')
        + (service ? ' · SERVICE: ' + t(service.label) + ' (' + t(service.category) + ', ' + t(service.classification) + ', ' + t(service.source) + ')' : ''));
  });
  const collection = d.collection;
  if (collection) {
    const confidence = collection.source_confidence || {};
    lines.push('', 'COLLECTION CONTROLS · evidence: ' + t(confidence.label));
    for (const row of list(collection.controls)) {
      lines.push(t(row.label) + ': ' + (row.status === 'found' ? 'FOUND' : row.status === 'not_found' ? 'NOT FOUND (not ruled out)' : 'UNKNOWN'));
    }
    lines.push(...list(confidence.reasons).map(t), t(confidence.limits), 'Use "Check controls and history" for details.');
  }
  lines.push('', ...list(d.notes).map(t), 'Retrieved: ' + t(d.retrieved_at) + '.');
  return lines.join('\n');
}
async function showTokenHolders(address, button) {
  const output = $('txHoldersOutput');
  if (!TX || button.disabled) return;
  const transaction = TX;
  output.classList.remove('hidden');
  if (NET_BY[TX.network]?.family !== 'EVM' || !/^0x[0-9a-fA-F]{40}$/.test(address || '')) {
    output.textContent = 'Supply and holders need a contract address on an EVM network.';
    return;
  }
  button.disabled = true;
  output.textContent = 'Reading supply and holders…';
  try {
    const data = await api('/api/v1/intel/contract/' + encodeURIComponent(TX.network) + '/' + address + '?section=holders');
    if (TX === transaction) output.textContent = tokenHoldersText(data);
  } catch (err) {
    if (TX === transaction) output.textContent = 'Supply and holders could not be read, so they are unknown. ' + chainText(err && err.message, 200);
  } finally {
    button.disabled = false;
  }
}
$('txHoldersBtn').addEventListener('click', () => showTokenHolders(TX && TX.to, $('txHoldersBtn')));
$('txNftProfileBtn').addEventListener('click', () => showTokenHolders($('txNftContract').value.trim(), $('txNftProfileBtn')));
function txPreviewText(data) {
  const t = value => chainText(value, 200);
  const lines = [t(data.note), 'Status: ' + t(data.status) + ' · block ' + t(data.block) + ' · ' + t(data.timestamp),
    'From: ' + t(data.from), 'To: ' + t(data.to), 'Fee: ' + t(data.fee) + ' ' + (data.fee_asset ? t(data.fee_asset) : ''),
    'Transfers: ' + t(data.transfer_count)];
  for (const x of data.transfers || []) lines.push('  ' + t(x.amount) + ' ' + t(x.asset) + ': ' + t(x.from_address) + ' -> ' + t(x.to_address));
  if (data.transfer_count > (data.transfers || []).length) lines.push('  More transfers are not shown.');
  lines.push('Source: ' + t(data.source));
  return lines.join('\n');
}
$('txPreviewBtn').addEventListener('click', async () => {
  const output = $('txPreview'), button = $('txPreviewBtn');
  const network = $('txNetwork').value, hash = $('txHash').value.trim();
  if (button.disabled) return;
  output.classList.remove('hidden');
  if (!hash) { output.textContent = 'Enter a transaction hash first.'; return; }
  $('txResult').classList.add('hidden'); $('txMessage').classList.add('hidden');
  button.disabled = true;
  output.textContent = 'Loading preview…';
  try {
    output.textContent = txPreviewText(await api('/api/v1/intel/tx/' + encodeURIComponent(network) + '/' + encodeURIComponent(hash) + '?preview=true'));
  } catch (err) {
    output.textContent = 'Preview unavailable. ' + chainText(err && err.message, 200);
  } finally {
    button.disabled = false;
  }
});
$('txNftForm').addEventListener('submit', async event => {
  event.preventDefault();
  const output = $('txNftOutput'), button = $('txNftBtn');
  const contract = $('txNftContract').value.trim(), token = $('txNftId').value.trim();
  if (!TX || button.disabled) return;
  const transaction = TX;
  output.classList.remove('hidden');
  if (NET_BY[TX.network]?.family !== 'EVM' || !/^0x[0-9a-fA-F]{40}$/.test(contract) || !/^\d{1,78}$/.test(token)) {
    output.textContent = 'Enter an NFT contract address and a numeric token ID on an EVM network.';
    return;
  }
  button.disabled = true;
  output.textContent = 'Reading transfer events…';
  try {
    const data = await api('/api/v1/intel/contract/' + encodeURIComponent(TX.network) + '/' + contract + '?section=nft&token_id=' + token);
    if (TX === transaction) output.textContent = nftTimelineText(data);
  } catch (err) {
    if (TX === transaction) output.textContent = 'The NFT timeline is unavailable. ' + chainText(err && err.message, 200);
  } finally {
    button.disabled = false;
  }
});
// The verified ABI as the explorer returned it (the selector fields AMLPro adds are left out).
function abiExport(data) {
  if (!data || data.provider_verified !== true || !Array.isArray(data.abi) || !data.abi.length) return null;
  return {
    contract: data.address, network: data.network, contract_name: data.contract_name || null,
    source: data.verification_source || null, source_url: data.source_url || null, retrieved_at: data.retrieved_at || null,
    complete: !data.abi_truncated,
    abi: data.abi.map(item => { const {signature, selector, ...entry} = item; return entry; })
  };
}
let txAbi = null;
$('txAbiBtn').addEventListener('click', () => {
  if (!txAbi || txAbi.tx !== TX) return;
  download('abi-' + txAbi.body.network + '-' + txAbi.body.contract + '.json', JSON.stringify(txAbi.body, null, 2), 'application/json');
});
$('txForensicsBtn').addEventListener('click', async () => {
  const output = $('txForensicsOutput'), button = $('txForensicsBtn');
  if (!TX || button.disabled) return;
  const transaction = TX;
  output.classList.remove('hidden');
  if (NET_BY[TX.network]?.family !== 'EVM' || !TX.to) {
    output.textContent = 'This check needs an EVM transaction with a destination address. Controls and history are unknown.';
    return;
  }
  button.disabled = true;
  output.textContent = 'Checking controls and history…';
  try {
    const data = await api('/api/v1/intel/contract/' + encodeURIComponent(TX.network) + '/' + encodeURIComponent(TX.to) + '?section=forensics');
    if (TX !== transaction) return;
    output.textContent = contractForensicsText(data);
    const record = data.implementation_abi;
    const implementation = record && abiExport({...record, network: data.network, provider_verified: true});
    if (implementation) {
      // Behind a proxy the implementation holds most functions, so it goes into the same download.
      const own = txAbi && txAbi.tx === transaction ? txAbi.body : {contract: data.address, network: data.network, abi: null};
      txAbi = {tx: transaction, body: {...own, implementation}};
      $('txAbiBtn').classList.remove('hidden');
    }
  } catch (err) {
    if (TX === transaction) output.textContent = 'Controls and history could not be checked, so they are unknown. ' + chainText(err && err.message, 200);
  } finally {
    if (TX === transaction) button.disabled = false;
  }
});
$('txContractBtn').addEventListener('click', async () => {
  const output = $('txContractOutput'), button = $('txContractBtn');
  if (!TX || button.disabled) return;
  const transaction = TX;
  if (NET_BY[TX.network]?.family !== 'EVM') {
    output.textContent = 'Contract ABI inspection is currently available only for EVM networks with a configured Blockscout source.';
    return;
  }
  if (!TX.to) {
    output.textContent = 'The transaction response has no destination address to inspect; no contract is inferred.';
    return;
  }
  button.disabled = true;
  output.textContent = 'Loading provider contract metadata…';
  try {
    const address = encodeURIComponent(TX.to), network = encodeURIComponent(TX.network);
    const [metadata, proxy] = await Promise.allSettled([
      api('/api/v1/intel/contract/' + network + '/' + address),
      api('/api/v1/intel/proxy/' + network + '/' + address)
    ]);
    if (TX === transaction) {
      if (metadata.status === 'rejected' && proxy.status === 'rejected') {
        output.textContent = 'Provider contract and on-chain proxy evidence are unavailable for this request. No verification, proxy, owner, creator, or creation-transaction conclusion is available.';
      } else {
        const body = metadata.status === 'fulfilled' ? abiExport(metadata.value) : null;
        if (body) {
          const kept = txAbi && txAbi.tx === transaction ? txAbi.body.implementation : null;
          txAbi = {tx: transaction, body: kept ? {...body, implementation: kept} : body};
          $('txAbiBtn').classList.remove('hidden');
        }
        output.textContent = contractInspectionText(
          metadata.status === 'fulfilled' ? metadata.value : {},
          proxy.status === 'fulfilled' ? proxy.value : null
        );
      }
    }
  } catch {
    if (TX !== transaction) return;
    output.textContent = 'Provider contract metadata is unavailable for this request. No verification, proxy, owner, creator, or creation-transaction conclusion is available.';
  } finally {
    if (TX === transaction) button.disabled = false;
  }
});

// S3.18.02: 7×24 UTC grid and gap statistics. One event has no gap: statistics say "not available", never 0.
function timingHtml(t, grain) {
  const g = t[grain] || t.transfer, gp = g.gaps, span = v => v === null || v === undefined ? 'not available' :
    v < 60 ? `${v} s` : v < 3600 ? `${(v / 60).toFixed(1)} min` : v < 86400 ? `${(v / 3600).toFixed(1)} h` : `${(v / 86400).toFixed(1)} days`;
  const pick = ['transfer', 'transaction'].map(k => `<label><input type="radio" name="timingGrain" value="${k}"${k === grain ? ' checked' : ''}> per ${k}</label>`).join(' ');
  const head = '<tr><th scope="col">UTC</th>' + g.grid.hours.map(h => `<th scope="col">${h}</th>`).join('') + '</tr>';
  const body = g.grid.weekdays.map((d, i) => `<tr><th scope="row">${esc(d)}</th>` + g.grid.counts[i].map(n => `<td>${n || ''}</td>`).join('') + '</tr>').join('');
  return `<details class="mt" id="wTiming" data-grain="${esc(grain)}"><summary>Timing (UTC), ${esc(g.grid.denominator)} ${esc(grain)}s</summary>` +
    `<fieldset class="formrow" style="border:0;padding:0"><legend class="hint">Count</legend>${pick}</fieldset>` +
    `<p class="hint">Gaps between consecutive ${esc(grain)}s (${esc(gp.gaps)}): shortest ${esc(span(gp.min))}, median ${esc(span(gp.median))}, mean ${esc(span(gp.mean))}, ` +
    `90% within ${esc(span(gp.p90))}, longest ${esc(span(gp.max))}. First ${esc(gp.first_activity || 'not available')}, last ${esc(gp.last_activity || 'not available')}.` +
    `${gp.not_available ? ' ' + esc(gp.not_available) : ''}</p>` +
    `<div class="tablewrap"><table class="compact"><caption class="hint">${esc(grain)}s by weekday and hour, UTC (of ${esc(g.grid.denominator)})</caption>${head}${body}</table></div>` +
    `<p class="hint">${esc(t.note)} ${esc(t.methodology)}</p></details>`;
}
document.addEventListener('change', ev => {
  if (ev.target && ev.target.name === 'timingGrain' && globalThis.lastWalletProfile && globalThis.lastWalletProfile.timing) {
    const box = document.getElementById('wTiming');
    if (box) { box.outerHTML = timingHtml(globalThis.lastWalletProfile.timing, ev.target.value); const again = document.getElementById('wTiming'); if (again) again.open = true; }
  }
});
globalThis.timingHtml = timingHtml;
