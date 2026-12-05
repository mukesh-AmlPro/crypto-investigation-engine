// AMLPro Crypto Investigator: investigation pages (wallet, transaction, graph,
// cross-chain, workspace, labels, network centre, sanctions, data transparency).
'use strict';
const esc = s => escapeHtml(s);
let NETS = [], NET_BY = {}, CLASSIFICATIONS = [], CATEGORIES = [];
let W = {profile: null, rows: [], page: 0, cursor: null};
const PAGE_SIZE = 25;
const PAGE_TITLES = {overview: 'Crypto Investigator', wallet: 'Wallet intelligence', transaction: 'Transaction investigation',
  graph: 'Auto trace', flow: 'Fund flow canvas', crosschain: 'Cross-chain correlation', history: 'Wallet history download', screen: 'Address screening', scam: 'Scam network analysis', playbooks: 'Investigation playbooks', control: 'Control centre', watchlist: 'Watchlist', investigations: 'Saved investigations',
  cases: 'Cases', labels: 'Address labels', networks: 'Network centre', sanctions: 'Sanctions data', data: 'Data transparency',
  accountSecurity: 'Account security', auditAdmin: 'Audit trail', userAdmin: 'Users'};

function notify(text, type = '') {
  const t = $('toast'); t.textContent = text; t.className = 'toast message' + (type ? ' ' + type : '');
  clearTimeout(notify.timer); notify.timer = setTimeout(() => t.classList.add('hidden'), 6000);
}
function badgeClass(band) { return 'badge b-' + String(band || 'Insufficient').split(' ')[0]; }
function sancClass(c) { return 'badge ' + (/Confirmed|Potential/.test(c || '') ? 'b-bad' : /Historical|Insufficient/.test(c || '') ? 'b-warn' : 'b-ok'); }
function fmtTime(v) { if (!v) return '—'; try { return new Date(v).toLocaleString(); } catch { return v; } }
function netName(id) { return (NET_BY[id] || {}).name || id; }
function addrLink(net, a, label) { return a ? `<span class="link mono" data-investigate="${esc(a)}" data-net="${esc(net)}" title="${esc(a)}">${esc(label || short(a))}</span>` : '—'; }
function txLink(net, h) { return h ? `<span class="link mono" data-tx="${esc(h)}" data-net="${esc(net)}" title="${esc(h)}">${esc(short(h))}</span>` : '—'; }
function table(headers, rows) {
  if (!rows.length) return '<div class="empty">No records</div>';
  return '<table><thead><tr>' + headers.map(h => `<th>${esc(h)}</th>`).join('') + '</tr></thead><tbody>' +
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
  if (loaders[name]) loaders[name]().catch(e => notify(e.message, 'error'));
  window.scrollTo(0, 0);
}
window.addEventListener('hashchange', showPage);
document.addEventListener('click', e => {
  const inv = e.target.closest('[data-investigate]');
  if (inv) { e.preventDefault(); investigateWallet(inv.dataset.net, inv.dataset.investigate); return; }
  const tx = e.target.closest('[data-tx]');
  if (tx) { e.preventDefault(); investigateTx(tx.dataset.net, tx.dataset.tx); }
});

async function initIntel() {
  try {
    const d = await api('/api/v1/chains');
    NETS = d.networks; NET_BY = Object.fromEntries(NETS.map(n => [n.id, n]));
    $('apiState').textContent = 'API connected';
    ['txNetwork', 'trNetwork', 'ccSrcNet', 'ccDstNet', 'wlNetwork', 'lbNetwork', 'snNetwork'].forEach(id => fillNetworkSelect(id, false));
    fillNetworkSelect('walletNetwork', true);
    if (typeof initFlowCanvas === 'function') initFlowCanvas();
  } catch (e) { $('apiState').textContent = 'API unavailable'; notify(e.message, 'error'); }
  try { const l = await api('/api/v1/labels?limit=1'); CLASSIFICATIONS = l.classifications; CATEGORIES = l.categories;
    $('lbClass').innerHTML = CLASSIFICATIONS.map(c => `<option>${esc(c)}</option>`).join('');
    $('lbCategory').innerHTML = CATEGORIES.map(c => `<option>${esc(c)}</option>`).join(''); } catch {}
  const admin = signedInUser && signedInUser.role === 'super_admin';
  document.querySelectorAll('.admin-only').forEach(el => el.classList.toggle('hidden', !admin));
  showPage();
  // A search started on the public website continues here after sign-in.
  let pending = null; try { pending = sessionStorage.getItem('amlpro_pending_search'); sessionStorage.removeItem('amlpro_pending_search'); } catch {}
  if (pending) { location.hash = '#overview'; $('quickInput').value = pending; $('quickForm').requestSubmit(); }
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
  $('statInv').textContent = inv.items.length;
}
$('quickForm').addEventListener('submit', async e => {
  e.preventDefault(); const q = $('quickInput').value.trim(); $('quickChoices').innerHTML = '';
  try {
    const d = await api('/api/v1/chains/detect/' + encodeURIComponent(q));
    if (d.candidates.length === 1) return investigateWallet(d.candidates[0].id, q);
    if (d.candidates.length) {
      msg($('quickMessage'), 'This address format matches several networks. Choose one:', '');
      $('quickChoices').innerHTML = d.candidates.map(c => `<button class="btn secondary" type="button" data-investigate="${esc(q)}" data-net="${esc(c.id)}">${esc(c.name)}</button>`).join('');
      return;
    }
    const evmTx = /^0x[0-9a-fA-F]{64}$/.test(q), hex64 = /^[0-9a-fA-F]{64}$/.test(q);
    const nets = evmTx ? NETS.filter(n => n.family === 'EVM') : hex64 ? NETS.filter(n => ['bitcoin', 'litecoin', 'dogecoin', 'bitcoin-cash', 'tron', 'cardano', 'xrp-ledger', 'stellar', 'cosmos', 'monero'].includes(n.id)) : NETS;
    msg($('quickMessage'), 'Not a recognised wallet address. If this is a transaction hash, choose its network:', '');
    $('quickChoices').innerHTML = nets.map(n => `<button class="btn secondary" type="button" data-tx="${esc(q)}" data-net="${esc(n.id)}">${esc(n.name)}</button>`).join('');
  } catch (err) { msg($('quickMessage'), err.message, 'error'); }
});

// ------------------------------------------------------------------ wallet intelligence
$('walletForm').addEventListener('submit', e => { e.preventDefault(); investigateWallet($('walletNetwork').value, $('walletAddress').value.trim()); });

$('v4PoolHistoryGo').addEventListener('click', async () => {
  const network = $('walletNetwork').value;
  const manager = $('v4PoolManager').value.trim();
  const poolId = $('v4PoolId').value.trim();
  const fromBlock = Number($('v4FromBlock').value);
  const toBlock = Number($('v4ToBlock').value);
  if (!network) return msg($('v4PoolHistoryMessage'), 'Select an EVM network in the wallet investigator first.', 'error');
  if (!/^0x[0-9a-fA-F]{40}$/.test(manager)) return msg($('v4PoolHistoryMessage'), 'Enter a valid 20-byte PoolManager address.', 'error');
  if (!/^0x[0-9a-fA-F]{64}$/.test(poolId)) return msg($('v4PoolHistoryMessage'), 'Enter a valid 32-byte pool ID.', 'error');
  if (!Number.isSafeInteger(fromBlock) || !Number.isSafeInteger(toBlock) || fromBlock < 0 || toBlock < fromBlock || toBlock - fromBlock + 1 > 2000) {
    return msg($('v4PoolHistoryMessage'), 'Enter a valid block range of at most 2,000 blocks.', 'error');
  }
  const button = $('v4PoolHistoryGo');
  button.disabled = true; button.textContent = 'Inspecting…';
  msg($('v4PoolHistoryMessage'), 'Querying bounded PoolManager receipt logs…', '');
  $('v4PoolHistoryResult').innerHTML = '';
  try {
    const result = await api(`/api/v1/intel/pool-history/${encodeURIComponent(network)}/${encodeURIComponent(manager)}/${encodeURIComponent(poolId)}?from_block=${fromBlock}&to_block=${toBlock}`);
    const swaps = result.swaps || [];
    const liquidity = result.liquidity_events || [];
    const initializations = result.pool_initializations || [];
    let html = `<div class="notice"><b>Pool history coverage:</b> ${swaps.length} swap(s), ${liquidity.length} liquidity modification(s), ${initializations.length} initialization event(s); ${result.logs_inspected} of ${result.logs_returned_by_provider} provider log(s) inspected. ${result.truncated ? 'Result is truncated by a safety limit.' : 'Within configured limits.'}<p class="hint">${esc(result.interpretation)}</p></div>`;
    html += table(['Coverage section', 'Decoded', 'Malformed', 'Logs scanned', 'Truncated'], result.coverage.map(x => [esc(x.section), esc(x.decoded_count), esc(x.malformed_event_count), esc(x.scanned_log_count), esc(x.truncated ? 'Yes' : 'No')]));
    if (initializations.length) html += table(['Initialize', 'Currency 0', 'Currency 1', 'Fee raw', 'Tick spacing', 'Hooks', 'Initial tick', 'Log'], initializations.map(x => [
      esc(x.pool_id), x.currency0 === '0x' + '0'.repeat(40) ? 'Native' : addrLink(network, x.currency0, x.currency0),
      x.currency1 === '0x' + '0'.repeat(40) ? 'Native' : addrLink(network, x.currency1, x.currency1),
      esc(x.fee_raw), esc(x.tick_spacing), x.hooks === '0x' + '0'.repeat(40) ? 'None' : addrLink(network, x.hooks, x.hooks),
      esc(x.tick), esc(x.log_index ?? '—')
    ]));
    if (swaps.length) html += table(['Swap', 'Sender', 'Currency 0', 'Currency 1', 'Amount 0 raw', 'Amount 1 raw', 'Tick', 'Block / log'], swaps.map(x => [
      esc(x.event_shape), addrLink(network, x.sender),
      x.token0_is_native ? 'Native' : (x.currency0 ? addrLink(network, x.currency0, x.currency0) : 'Unknown'),
      x.token1_is_native ? 'Native' : (x.currency1 ? addrLink(network, x.currency1, x.currency1) : 'Unknown'),
      esc(x.amount0_raw), esc(x.amount1_raw), esc(x.tick), esc((x.block_number ?? '—') + ' / ' + (x.log_index ?? '—'))
    ]));
    if (liquidity.length) html += table(['Liquidity modification', 'Sender', 'Tick range', 'Delta raw', 'Action', 'Salt', 'Block / log'], liquidity.map(x => [
      esc(x.pool_id), addrLink(network, x.sender), esc(x.tick_lower + '–' + x.tick_upper),
      esc(x.liquidity_delta_raw), esc(x.liquidity_action), esc(x.salt), esc((x.block_number ?? '—') + ' / ' + (x.log_index ?? '—'))
    ]));
    html += table(['Party', 'Sanctions', 'Labels'], result.parties.map(x => [addrLink(network, x.address), esc(x.sanctions), esc((x.labels || []).map(l => l.label).join(', ') || '—')]));
    $('v4PoolHistoryResult').innerHTML = html;
    msg($('v4PoolHistoryMessage'), 'Pool history retrieved.', 'success');
  } catch (err) {
    msg($('v4PoolHistoryMessage'), err.message, 'error');
  } finally {
    button.disabled = false; button.textContent = 'Inspect pool history';
  }
});

$('balancerPoolHistoryGo').addEventListener('click', async () => {
  const network = $('walletNetwork').value;
  const vault = $('balancerVault').value.trim();
  const poolId = $('balancerPoolId').value.trim();
  const fromBlock = Number($('balancerFromBlock').value);
  const toBlock = Number($('balancerToBlock').value);
  if (!network) return msg($('balancerPoolHistoryMessage'), 'Select an EVM network in the wallet investigator first.', 'error');
  if (!/^0x[0-9a-fA-F]{40}$/.test(vault)) return msg($('balancerPoolHistoryMessage'), 'Enter a valid 20-byte Vault address.', 'error');
  if (!/^0x[0-9a-fA-F]{64}$/.test(poolId)) return msg($('balancerPoolHistoryMessage'), 'Enter a valid 32-byte pool ID.', 'error');
  if (!Number.isSafeInteger(fromBlock) || !Number.isSafeInteger(toBlock) || fromBlock < 0 || toBlock < fromBlock || toBlock - fromBlock + 1 > 2000) {
    return msg($('balancerPoolHistoryMessage'), 'Enter a valid block range of at most 2,000 blocks.', 'error');
  }
  const button = $('balancerPoolHistoryGo');
  button.disabled = true; button.textContent = 'Inspecting…';
  msg($('balancerPoolHistoryMessage'), 'Querying bounded Balancer Vault receipt logs…', '');
  $('balancerPoolHistoryResult').innerHTML = '';
  try {
    const result = await api(`/api/v1/intel/balancer-pool-history/${encodeURIComponent(network)}/${encodeURIComponent(vault)}/${encodeURIComponent(poolId)}?from_block=${fromBlock}&to_block=${toBlock}`);
    const swaps = result.swaps || [];
    const liquidity = result.liquidity_events || [];
    const registry = result.registry_events || [];
    let html = `<div class="notice"><b>Balancer V2 pool history:</b> ${swaps.length} swap(s), ${liquidity.length} liquidity/asset-manager row(s), ${registry.length} pool registry event(s); ${result.logs_inspected} of ${result.logs_returned_by_provider} provider log(s) inspected. ${result.truncated ? 'Result is truncated by a safety limit.' : 'Within configured limits.'}<p class="hint">${esc(result.interpretation)}</p></div>`;
    html += table(['Coverage section', 'Decoded', 'Malformed', 'Logs scanned', 'Truncated'], result.coverage.map(x => [esc(x.section), esc(x.decoded_count ?? x.pool_balance_changed_row_count ?? x.pool_registered_count ?? '—'), esc(x.malformed_event_count), esc(x.scanned_log_count), esc(x.truncated ? 'Yes' : 'No')]));
    if (swaps.length) html += table(['Pool', 'Token in', 'Token out', 'Amount in raw', 'Amount out raw', 'Log'], swaps.map(x => [
      esc(x.pool_id), addrLink(network, x.token0_address, x.token0_address), addrLink(network, x.token1_address, x.token1_address),
      esc(x.amount0_raw), esc(x.amount1_raw), esc(x.log_index ?? '—')
    ]));
    if (liquidity.length) html += table(['Event', 'Liquidity provider / manager', 'Token', 'Delta / cash raw', 'Fee / managed raw', 'Action', 'Log'], liquidity.map(x => [
      esc(x.event_type), addrLink(network, x.liquidity_provider || x.asset_manager),
      x.token_address ? addrLink(network, x.token_address, x.token_address) : '—',
      esc(x.delta_raw ?? x.cash_delta_raw), esc(x.protocol_fee_raw ?? x.managed_delta_raw),
      esc(x.liquidity_action || 'asset-manager update'), esc(x.log_index ?? '—')
    ]));
    if (registry.length) html += table(['Registry event', 'Pool contract', 'Specialization', 'Tokens', 'Asset managers', 'Log'], registry.map(x => [
      esc(x.event_type), x.pool_address ? addrLink(network, x.pool_address, x.pool_address) : '—',
      esc(x.specialization ?? '—'), (x.tokens || []).map(a => addrLink(network, a, a)).join(', ') || '—',
      (x.asset_managers || []).map(a => addrLink(network, a, a)).join(', ') || '—', esc(x.log_index ?? '—')
    ]));
    html += table(['Party / contract', 'Sanctions', 'Labels'], result.parties.map(x => [addrLink(network, x.address, x.address), esc(x.sanctions), esc((x.labels || []).map(l => l.label).join(', ') || '—')]));
    $('balancerPoolHistoryResult').innerHTML = html;
    msg($('balancerPoolHistoryMessage'), 'Balancer pool history retrieved.', 'success');
  } catch (err) {
    msg($('balancerPoolHistoryMessage'), err.message, 'error');
  } finally {
    button.disabled = false; button.textContent = 'Inspect Balancer pool';
  }
});


async function investigateWallet(network, address) {
  location.hash = '#wallet'; $('walletAddress').value = address;
  if (!network) {
    const d = await api('/api/v1/chains/detect/' + encodeURIComponent(address)).catch(e => ({candidates: [], error: e.message}));
    if (d.candidates.length !== 1) {
      msg($('walletMessage'), d.candidates.length ? 'Several networks match this format. Choose the network in the list, then Investigate.' : 'Address format not recognised for any supported network.', d.candidates.length ? '' : 'error');
      if (d.candidates.length) $('walletNetwork').value = d.candidates[0].id;
      return;
    }
    network = d.candidates[0].id;
  }
  $('walletNetwork').value = network; currentNetwork = network;
  $('walletGo').disabled = true; $('walletGo').textContent = 'Investigating…';
  msg($('walletMessage'), `Retrieving ${netName(network)} data, screening and analysing…`, '');
  try {
    const p = await api(`/api/v1/intel/wallet/${encodeURIComponent(network)}/${encodeURIComponent(address)}?pages=${$('walletPages').value}`);
    W = {profile: p, rows: p.transfers || [], page: 0, cursor: p.coverage.next_cursor};
    renderWallet(p); $('walletMessage').classList.add('hidden');
  } catch (err) { msg($('walletMessage'), err.message, 'error'); $('walletResult').classList.add('hidden'); }
  finally { $('walletGo').disabled = false; $('walletGo').textContent = 'Investigate wallet'; }
}
function renderWallet(p) {
  $('walletResult').classList.remove('hidden');
  $('wTitle').textContent = `${p.network_name} wallet`; $('wAddress').textContent = p.address;
  const bal = p.balance || {}; const cov = p.coverage || {};
  const kv = [['Network', p.network_name], ['Balance', bal.error ? 'Unavailable' : `${bal.balance ?? '—'} ${bal.asset || ''}`],
    ['Tokens held', bal.tokens ? bal.tokens.length : '—'], ['Transactions (sample)', p.transaction_count_in_sample],
    ['First seen (sample)', fmtTime(p.first_seen_in_sample)], ['Last seen (sample)', fmtTime(p.last_seen_in_sample)],
    ['Counterparties', p.counterparties.length], ['History', cov.complete_history ? 'Complete' : cov.history_error ? 'Unavailable' : 'Partial sample']];
  const nftCov = cov.nft_history_coverage;
  $('wKv').innerHTML = kv.map(([k, v]) => `<div><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('') +
    (nftCov ? `<div style="grid-column:1/-1"><small>NFT RPC history coverage</small><b>${nftCov.erc721_transfer_count} ERC-721 · ${nftCov.erc1155_transfer_count} ERC-1155 · ${nftCov.malformed_event_count} malformed · ${nftCov.truncated ? 'truncated' : 'within log cap'}</b><span class="hint">${esc(nftCov.coverage_note)} Scanned blocks ${esc(nftCov.scanned_block_start ?? '—')}–${esc(nftCov.scanned_block_end ?? '—')} across ${nftCov.page_count} page(s).</span></div>` : '');
  // Risk
  const r = p.risk; $('wRiskBadge').className = badgeClass(r.band);
  $('wRiskBadge').textContent = r.band + (r.score != null ? ` · ${r.score}` : '');
  $('wRisk').innerHTML = table(['Factor', 'Weight', 'Score', 'Explanation'], r.factors.map(f =>
    [esc(f.factor), f.weight + '%', f.available ? esc(f.score) : 'n/a', esc(f.explanation)])) +
    r.overrides.map(o => `<div class="notice">${esc(o)}</div>`).join('') + `<p class="hint">${esc(r.disclaimer)} Methodology ${esc(r.methodology_version)}.</p>`;
  // Sanctions & exposure
  const s = p.sanctions; $('wSancBadge').className = sancClass(s.classification); $('wSancBadge').textContent = s.classification;
  const matches = (s.confirmed || []).concat(s.potential || []).map(m => `<div class="ind on"><b>${esc(m.entity_name)}</b> · ${esc(m.source)} · ${esc((m.programs || []).join(', '))}<br><span class="hint">Listed as ${esc(m.currency_code)} address on ${esc((m.listed_networks || []).join(', '))}. ${esc(m.reason || '')}</span> <a class="link" href="${esc(m.source_url)}" target="_blank" rel="noopener">source</a></div>`).join('');
  const ex = p.exposure;
  $('wSanctions').innerHTML = matches + (s.note ? `<p class="hint">${esc(s.note)}</p>` : '') +
    `<p><b>Exposure:</b> <span class="${sancClass(ex.classification)}">${esc(ex.classification)}</span></p>` +
    (ex.direct_sanctioned.length ? table(['Counterparty', 'Result', 'Entity'], ex.direct_sanctioned.map(d => [addrLink(p.network, d.address), esc(d.classification), esc(d.entities.join(', '))])) : '') +
    (ex.direct_high_risk.length ? '<p class="hint">High-risk labelled counterparties:</p>' + table(['Counterparty', 'Labels'], ex.direct_high_risk.map(d => [addrLink(p.network, d.address), esc(d.labels.join(', '))])) : '') +
    `<p class="hint">${esc(ex.indirect)}</p>`;
  // Balances & volumes
  $('wBalSource').textContent = bal.source ? `${bal.source} · ${fmtTime(bal.retrieved_at)}` : '';
  $('wBalances').innerHTML = bal.error ? `<div class="message error">${esc(bal.error)}</div>` :
    table(['Asset', 'Contract / issuer', 'Balance'], [[`<b>${esc(bal.asset)}</b>`, 'native', esc(bal.balance)]].concat((bal.tokens || []).map(t => [esc(t.asset), `<span class="mono">${esc(short(t.contract))}</span>`, esc(t.balance) + (t.decimals_known === false ? ' <span class="hint">(raw units)</span>' : '')])));
  $('wVolumes').innerHTML = table(['Asset', 'Incoming', 'Outgoing', 'In #', 'Out #'], p.volumes.map(v => [esc(v.asset), esc(v.incoming), esc(v.outgoing), v.in_count, v.out_count]));
  const vaultEvents = p.vault_events || [];
  const vaultCov = cov.vault_history_coverage;
  $('wVaultEvents').innerHTML = (vaultCov ? `<div class="notice"><b>Vault history coverage:</b> ${vaultCov.deposit_count} deposit(s), ${vaultCov.withdraw_count} withdrawal(s), ${vaultCov.malformed_event_count} malformed event(s), ${vaultCov.scanned_log_count} vault log(s) across ${vaultCov.page_count} page(s). ${vaultCov.truncated ? 'Log cap reached.' : ''}<p class="hint">${esc(vaultCov.coverage_note)} Scanned blocks ${esc(vaultCov.scanned_block_start ?? '—')}–${esc(vaultCov.scanned_block_end ?? '—')}.</p></div>` : '') +
    (vaultEvents.length ? table(['Event', 'Direction', 'Vault', 'Sender', 'Owner', 'Receiver', 'Assets (raw)', 'Shares (raw)', 'Log', 'Participant screening'], vaultEvents.map(x => [
      esc(x.event_type), esc(x.direction), addrLink(p.network, x.vault_contract, x.vault_contract),
      addrLink(p.network, x.sender), addrLink(p.network, x.owner), addrLink(p.network, x.receiver),
      esc(x.assets_raw), esc(x.shares_raw), esc(x.log_index ?? '—'),
      esc(Object.entries(x.participant_screening || {}).map(([a, s]) => short(a) + ': ' + s.classification).join('; '))
    ])) : '<p class="hint">No decoded ERC-4626-compatible vault events in the returned partial RPC sample. This does not establish that no vault activity occurred.</p>');
  const protocolEvents = p.protocol_events || [];
  const protocolCov = cov.protocol_history_coverage;
  $('wProtocolEvents').innerHTML = (protocolCov ? `<div class="notice"><b>Protocol history coverage:</b> ${protocolCov.dex_swap_count} DEX swap(s) (${protocolCov.balancer_v2_swap_count || 0} Balancer V2-compatible), ${protocolCov.balancer_v2_pool_balance_changed_event_count || 0} Balancer V2 liquidity-change event(s), ${protocolCov.balancer_v2_pool_balance_managed_event_count || 0} asset-manager event(s), ${protocolCov.lending_event_count} lending event(s), ${protocolCov.malformed_event_count} malformed event(s), ${protocolCov.scanned_log_count} log(s) across ${protocolCov.page_count} page(s). ${protocolCov.truncated ? 'Log cap reached.' : ''}<p class="hint">${esc(protocolCov.coverage_note)} Scanned blocks ${esc(protocolCov.scanned_block_start ?? '—')}–${esc(protocolCov.scanned_block_end ?? '—')}.</p></div>` : '') +
    (protocolEvents.length ? table(['Class', 'Event', 'Contract / pool', 'Participants', 'Raw values', 'Block', 'Log', 'Participant screening'], protocolEvents.map(x => [
      esc(x.event_class), esc(x.event_type + (x.event_shape ? ' · ' + x.event_shape : '')),
      x.contract_address ? addrLink(p.network, x.contract_address, x.contract_address) : '—',
      (x.participants || []).map(a => addrLink(p.network, a)).join(', '),
      esc(Object.entries(x).filter(([k, v]) => k.endsWith('_raw') && v != null).map(([k, v]) => k + ': ' + v).join('; ') || '—'),
      esc(x.block_number ?? '—'), esc(x.log_index ?? '—'),
      esc(Object.entries(x.participant_screening || {}).map(([a, s]) => short(a) + ': ' + s.classification).join('; '))
    ])) : '<p class="hint">No decoded DEX or lending events in the returned partial RPC sample. This does not establish that no protocol activity occurred.</p>');
  const incidentMatches = p.incident_matches || [];
  $('wIncidents').innerHTML = incidentMatches.length ? table(['Incident type', 'Network', 'Address', 'Transaction', 'Reviewed evidence'], incidentMatches.map(x => [
    esc(x.scam_type), esc(x.network), addrLink(p.network, x.address),
    x.tx_hash ? esc(short(x.tx_hash)) : '—',
    (x.evidence_urls || []).map(url => '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">Source</a>').join(', ') || 'No source URL supplied'
  ])) : '<p class="hint">No Super Admin-accepted incident reports match this wallet or its returned counterparties. Unverified and rejected submissions are excluded.</p>';
  // Counterparties
  $('wCounterparties').innerHTML = table(['Counterparty', 'Interactions', 'In / Out', 'Assets', 'Sanctions', 'Labels', 'First / last'],
    p.counterparties.slice(0, 60).map(c => [addrLink(p.network, c.address), c.interactions, `${c.in_count} / ${c.out_count}`,
      esc(Object.entries(c.assets).map(([a, v]) => `${a}: +${v.in} / -${v.out}`).join('; ')),
      `<span class="${sancClass(c.sanctions)}">${esc(c.sanctions || '—')}</span>`, esc((c.labels || []).map(l => l.label).join(', ') || '—'),
      esc(fmtTime(c.first_seen)) + '<br>' + esc(fmtTime(c.last_seen))]));
  // Behaviour
  const b = p.behaviour; $('wBehBadge').textContent = `${b.triggered_count} triggered`; $('wBehBadge').className = 'badge ' + (b.triggered_count ? 'b-warn' : 'b-ok');
  $('wBehaviour').innerHTML = `<p class="hint">Sample: ${b.sample_transfers} dated transfers · ${esc(b.period)} · ${esc(b.methodology_version)}</p>` +
    b.indicators.map(i => `<details class="ind ${i.triggered ? 'on' : ''}" ${i.triggered ? 'open' : ''}><summary>${i.triggered ? '⚠ ' : '✓ '}${esc(i.title)} — ${esc(i.calculation)}</summary><p><b>Rule:</b> ${esc(i.rule)}</p><p><b>Period:</b> ${esc(i.time_period)}</p>${i.evidence.length ? '<p><b>Evidence:</b> ' + i.evidence.slice(0, 8).map(ev => Object.entries(ev).map(([k, v]) => /tx/.test(k) ? `${esc(k)} ${txLink(p.network, v)}` : `${esc(k)} ${esc(short(v))}`).join(', ')).join(' | ') + '</p>' : ''}<p class="hint">${esc(i.limitations)}</p></details>`).join('');
  // Investigation assistant
  const ast = p.assistant || {findings: [], checked: [], notice: ''};
  $('wAsstBadge').textContent = `${ast.findings.length} lead(s)`; $('wAsstBadge').className = 'badge ' + (ast.findings.length ? 'b-warn' : 'b-ok');
  const confClass = c => c === 'High' ? 'b-bad' : c === 'Medium' ? 'b-warn' : 'b-ok';
  $('wAssistant').innerHTML = `<p class="hint">${esc(ast.notice)} · ${esc(ast.methodology_version || '')}</p>` +
    (ast.findings.length ? ast.findings.map(f => `<details class="ind on"><summary>${esc(f.title)} <span class="badge ${confClass(f.confidence)}">${esc(f.confidence)} confidence</span></summary>` +
      `<p><b>Why flagged:</b> ${esc(f.why)}</p><p><b>Rule:</b> ${esc(f.rule)}</p><p><b>Confidence basis:</b> ${esc(f.confidence_basis)}</p>` +
      `<p><b>Supporting transactions:</b> ${f.supporting_transactions.map(h => txLink(p.network, h)).join(', ') || '—'}</p>` +
      `<p><b>Alternative explanations:</b> ${esc(f.alternative_explanations.join(' '))}</p>` +
      (f.data_gaps.length ? `<p><b>Data gaps:</b> ${esc(f.data_gaps.join(' '))}</p>` : '') +
      `<details><summary class="hint">Evidence (${f.evidence.length})</summary><pre class="message" style="max-height:220px;overflow:auto">${esc(JSON.stringify(f.evidence, null, 2))}</pre></details></details>`).join('')
      : '<div class="empty">No leads in the retrieved sample.</div>') +
    `<p class="hint">Checks run: ${esc(ast.checked.join(', '))}</p>`;
  if ($('wApprovalsOut')) $('wApprovalsOut').textContent = 'Press Check approvals (EVM networks only).';
  // Labels & coverage
  $('wLabels').innerHTML = p.labels.length ? table(['Label', 'Classification', 'Source', 'Confidence'], p.labels.map(l => [esc(l.label), esc(l.classification), l.source_url ? `<a class="link" href="${esc(l.source_url)}" target="_blank" rel="noopener">${esc(l.source)}</a>` : esc(l.source), esc(l.confidence)])) : '<p class="hint">No labels. Absence of a label is not evidence of low risk.</p>';
  const pageProv = cov.page_provenance || [];
  $('wCoverage').innerHTML = `<p><b>History:</b> ${cov.complete_history ? 'complete' : 'partial'} · ${cov.pages_fetched} page(s) · ${cov.transfers} transfers${cov.more_available ? ' · more available' : ''}</p>` +
    (cov.history_error ? `<div class="message error">${esc(cov.history_error)}</div>` : '') + `<p class="hint">${esc(cov.coverage_note)}</p>` +
    (pageProv.length ? table(['Page', 'Source', 'Page complete', 'Coverage note', 'NFT blocks', 'Vault blocks', 'Protocol blocks'], pageProv.map(x => [
      esc(x.page), esc(x.source || '—'), esc(x.complete_history === true ? 'Yes' : x.complete_history === false ? 'No' : 'Unknown'),
      esc(x.coverage_note || '—'),
      x.nft_history_coverage ? esc((x.nft_history_coverage.scanned_block_start ?? '—') + '–' + (x.nft_history_coverage.scanned_block_end ?? '—')) : '—',
      x.vault_history_coverage ? esc((x.vault_history_coverage.scanned_block_start ?? '—') + '–' + (x.vault_history_coverage.scanned_block_end ?? '—')) : '—',
      x.protocol_history_coverage ? esc((x.protocol_history_coverage.scanned_block_start ?? '—') + '–' + (x.protocol_history_coverage.scanned_block_end ?? '—')) : '—'
    ])) : '') +
    `<p><b>Retrieved:</b> ${esc(fmtTime(p.generated_at))}</p>` + table(['Source', 'Type', 'Notes'], p.sources.map(x => [x.url ? `<a class="link" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a>` : esc(x.name), esc(x.type), esc(x.notes)])) +
    p.limitations.map(l => `<p class="hint">• ${esc(l)}</p>`).join('');
  const assets = [...new Set(W.rows.map(t => t.asset))];
  $('fAsset').innerHTML = '<option value="">All assets</option>' + assets.map(a => `<option>${esc(a)}</option>`).join('');
  $('wMore').disabled = !W.cursor; renderTxRows();
}
function filteredRows() {
  const d = $('fDir').value, a = $('fAsset').value, f = $('fFrom').value, to = $('fTo').value, min = parseFloat($('fMin').value), q = $('fText').value.trim().toLowerCase();
  return W.rows.filter(t => (!d || t.direction === d) && (!a || t.asset === a) && (!f || (t.timestamp || '') >= f) && (!to || (t.timestamp || '').slice(0, 10) <= to) &&
    (isNaN(min) || parseFloat(t.amount) >= min) && (!q || [t.tx_hash, t.from_address, t.to_address].some(x => String(x || '').toLowerCase().includes(q))));
}
function renderTxRows() {
  const rows = filteredRows(), pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  W.page = Math.min(W.page, pages - 1); const net = W.profile.network;
  const slice = rows.slice(W.page * PAGE_SIZE, (W.page + 1) * PAGE_SIZE);
  $('wTxRows').innerHTML = slice.length ? slice.map((t, i) => {
    const cp = t.direction === 'out' ? t.to_address : t.from_address;
    return `<tr><td>${esc(fmtTime(t.timestamp))}</td><td>${esc(t.direction || '—')}</td><td>${addrLink(net, cp)}</td><td>${esc(t.asset)}</td><td>${esc(t.amount)}</td><td>${esc(t.status || '—')}</td><td>${txLink(net, t.tx_hash)}</td><td><button class="btn secondary" type="button" data-addtx="${esc(t.tx_hash)}">+ Case</button></td></tr>`;
  }).join('') : '<tr><td colspan="8" class="empty">No transfers match the filters.</td></tr>';
  $('wPageInfo').textContent = `${rows.length} of ${W.rows.length} transfers · page ${W.page + 1}/${pages}`;
  $('wTxCaption').textContent = W.cursor ? 'More history is available from the source' : 'All retrieved history shown';
}
['fDir', 'fAsset', 'fFrom', 'fTo', 'fMin', 'fText'].forEach(id => $(id).addEventListener('input', () => { W.page = 0; renderTxRows(); }));
$('wPrev').addEventListener('click', () => { W.page = Math.max(0, W.page - 1); renderTxRows(); });
$('wNext').addEventListener('click', () => { W.page += 1; renderTxRows(); });
$('wTxRows').addEventListener('click', e => { const b = e.target.closest('[data-addtx]'); if (b) addReferenceToCase('transaction_hash', W.profile.network + ' transaction', b.dataset.addtx, 'From wallet investigation of ' + W.profile.address); });
$('wMore').addEventListener('click', async () => {
  if (!W.cursor) return; $('wMore').disabled = true;
  try {
    const d = await api(`/api/v1/chains/${W.profile.network}/address/${encodeURIComponent(W.profile.address)}/history?limit=50&cursor=${encodeURIComponent(W.cursor)}`);
    W.rows = W.rows.concat(d.items); W.cursor = d.next_cursor; renderTxRows(); notify(`Loaded ${d.items.length} more transfers`, 'success');
  } catch (e) { notify(e.message, 'error'); } finally { $('wMore').disabled = !W.cursor; }
});
$('wWatch').addEventListener('click', () => addToWatch(W.profile.network, W.profile.address, 'watch'));
$('wBookmark').addEventListener('click', () => addToWatch(W.profile.network, W.profile.address, 'bookmark'));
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
$('wJson').addEventListener('click', () => download(`amlpro-${W.profile.network}-${short(W.profile.address)}.json`, JSON.stringify(W.profile, null, 2), 'application/json'));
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
$('txForm').addEventListener('submit', e => { e.preventDefault(); investigateTx($('txNetwork').value, $('txHash').value.trim()); });
async function investigateTx(network, hash) {
  location.hash = '#transaction'; $('txNetwork').value = network; $('txHash').value = hash;
  $('txLookup').disabled = true; msg($('txMessage'), `Retrieving transaction from ${netName(network)}…`, '');
  try {
    const t = await api(`/api/v1/intel/tx/${encodeURIComponent(network)}/${encodeURIComponent(hash)}`); TX = t;
    $('txExecutionBtn').classList.toggle('hidden', NET_BY[network]?.family !== 'EVM');
    $('txSimulateBtn').classList.toggle('hidden', NET_BY[network]?.family !== 'EVM');
    $('txBalanceDeltaBtn').classList.toggle('hidden', NET_BY[network]?.family !== 'EVM');
    $('txContractBtn').classList.toggle('hidden', NET_BY[network]?.family !== 'EVM' || !(t.contract_created || t.to));
    $('txContract').innerHTML = '<p class="hint">Inspect the transaction target or newly deployed contract using latest-state RPC evidence.</p>';
    $('txBalanceDelta').innerHTML = '<p class="hint">Transaction-scoped native balance changes require provider prestateTracer diffMode support.</p>';
    $('txExecution').innerHTML = '<p class="hint">Optional provider-backed call tracing. Requires debug_traceTransaction support on the configured RPC.</p>';
    $('txResult').classList.remove('hidden'); $('txMessage').classList.add('hidden'); $('txId').textContent = t.tx_hash;
    $('txRiskBadge').className = badgeClass(t.risk.band); $('txRiskBadge').textContent = 'Risk: ' + t.risk.band;
    const kv = [['Network', netName(network)], ['Status', t.status || '—'], ['Block / ledger', t.block ?? '—'], ['Time', fmtTime(t.timestamp)],
      ['Fee', t.fee ? `${t.fee} ${t.fee_asset}` : '—'], ['Transfers', t.transfers.length], ['Contract interaction', t.contract_interaction ? 'Yes' + (t.method_id ? ` (${t.method_id})` : '') : (t.contract_types || []).join(', ') || 'No'],
      ['Source', t.source]];
    $('txKv').innerHTML = kv.map(([k, v]) => `<div><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('') +
      (t.privacy_note ? `<div style="grid-column:1/-1"><small>Privacy</small><b>${esc(t.privacy_note)}</b></div>` : '');
    const tokenFlow = t.token_flow;
    const nftFlow = t.nft_flow;
    const nftTransfers = t.nft_transfers || [];
    const approvalFlow = t.approval_flow;
    const tokenApprovals = t.token_approvals || [];
    const defiSwapFlow = t.defi_swap_flow;
    const defiSwaps = t.defi_swaps || [];
    const defiSwapMetadata = t.defi_swap_metadata;
    const defiLiquidityFlow = t.defi_liquidity_flow;
    const defiLiquidityEvents = t.defi_liquidity_events || [];
    const defiPoolInitializationFlow = t.defi_pool_initialization_flow;
    const defiPoolInitializations = t.defi_pool_initializations || [];
    const lendingFlow = t.lending_flow;
    const lendingEvents = t.lending_events || [];
    const lendingAssetMetadata = t.lending_asset_metadata;
    const vaultFlow = t.vault_flow;
    const vaultEvents = t.vault_events || [];
    const vaultAssetMetadata = t.vault_asset_metadata;
    const balancerLiquidityFlow = t.balancer_liquidity_flow;
    const balancerLiquidityEvents = t.balancer_liquidity_events || [];
    const evidenceIndex = t.evidence_index;
    $('txTransfers').innerHTML = table(['From', 'To', 'Asset', 'Amount', 'Type'], t.transfers.map(x => [addrLink(network, x.from_address), addrLink(network, x.to_address), esc(x.asset), esc(x.amount), esc(x.kind)])) +
      (tokenFlow ? `<div class="notice"><b>ERC-20 flow coverage:</b> ${tokenFlow.transfer_count} decoded transfer event(s) across ${tokenFlow.unique_contract_count} contract(s). ${tokenFlow.metadata_unknown_count} event(s) have unknown token decimals; ${tokenFlow.skipped_malformed_log_count} malformed event(s) skipped; ${tokenFlow.excluded_erc721_event_count || 0} ERC-721 event(s) excluded from this ERC-20 view. ${tokenFlow.truncated ? 'Receipt log scan reached its safety limit.' : ''}<p class="hint">${esc(tokenFlow.coverage_note)}</p>${tokenFlow.contracts.length ? '<p class="hint">Contracts: ' + tokenFlow.contracts.map(a => addrLink(network, a, a)).join(', ') + '</p>' : ''}</div>` : '') +
      (nftFlow ? `<div class="notice"><b>ERC-721 / ERC-1155 evidence:</b> ${nftFlow.erc721_transfer_count} ERC-721 movement(s), ${nftFlow.erc1155_transfer_count} ERC-1155 item movement(s), across ${nftFlow.unique_contract_count} contract(s). ${nftFlow.malformed_event_count} malformed event(s) skipped. ${nftFlow.truncated ? 'A receipt log or decoded-item safety limit was reached.' : ''}<p class="hint">${esc(nftFlow.coverage_note)}</p></div>` : '') +
      (nftTransfers.length ? table(['Standard', 'Contract', 'Token ID', 'From', 'To', 'Quantity (raw)'], nftTransfers.map(x => [esc(x.token_standard), addrLink(network, x.contract, x.contract), esc(x.token_id), addrLink(network, x.from_address), addrLink(network, x.to_address), esc(x.quantity_raw)])) : '') +
      (approvalFlow ? `<div class="notice"><b>Token approval evidence:</b> ${approvalFlow.approval_event_count} Approval event(s), ${approvalFlow.approval_for_all_event_count} ApprovalForAll event(s), ${approvalFlow.malformed_event_count} malformed event(s) skipped. ${approvalFlow.truncated ? 'A receipt log or output safety limit was reached.' : ''}<p class="hint">${esc(approvalFlow.coverage_note)}</p></div>` : '') +
      (tokenApprovals.length ? table(['Event', 'Contract', 'Owner', 'Operator / Spender', 'Observed state', 'Raw value'], tokenApprovals.map(x => [esc(x.event_type + ' · ' + x.standard), addrLink(network, x.contract, x.contract), addrLink(network, x.owner), addrLink(network, x.operator), esc(x.state), esc(x.approved_value_raw ?? (x.approved ? 'true' : 'false'))])) : '') +
      (defiSwapFlow ? `<div class="notice"><b>DEX swap event evidence:</b> ${defiSwapFlow.swap_event_count} swap event(s): ${defiSwapFlow.v2_compatible_event_count} V2-compatible, ${defiSwapFlow.v3_compatible_event_count} V3-compatible, ${defiSwapFlow.v4_compatible_event_count || 0} V4-compatible, ${defiSwapFlow.balancer_v2_compatible_event_count || 0} Balancer V2-compatible; ${defiSwapFlow.malformed_event_count} malformed event(s) skipped. ${defiSwapFlow.truncated ? 'A receipt log or output safety limit was reached.' : ''}<p class="hint">${esc(defiSwapFlow.coverage_note)}</p></div>` : '') +
      (defiSwapMetadata ? `<p class="hint">Pool token metadata: ${defiSwapMetadata.available_pool_count} complete, ${defiSwapMetadata.partial_pool_count} partial, ${defiSwapMetadata.unavailable_pool_count} unavailable; ${defiSwapMetadata.v4_singleton_event_count || 0} V4 singleton event(s); ${defiSwapMetadata.v4_currency_resolved_from_same_receipt_count || 0} V4 swap(s) resolved from same-receipt Initialize events; ${defiSwapMetadata.metadata_truncated ? 'pool inspection limit reached' : 'within pool limit'}. ${esc(defiSwapMetadata.coverage_note)}</p>` : '') +
      (defiSwaps.length ? table(['Event shape', 'Pool / manager / Vault', 'Pool ID', 'Token 0', 'Token 1', 'Sender', 'Recipient', 'Amount 0', 'Amount 1', 'Tick'], defiSwaps.map(x => [esc(x.event_shape), addrLink(network, x.pool || x.pool_manager, x.pool || x.pool_manager), esc(x.pool_id || '—'), x.token0_is_native ? 'Native' : (x.token0_address ? addrLink(network, x.token0_address) : 'Unknown'), x.token1_is_native ? 'Native' : (x.token1_address ? addrLink(network, x.token1_address) : 'Unknown'), x.sender ? addrLink(network, x.sender) : 'Not emitted', x.recipient ? addrLink(network, x.recipient) : 'Not emitted', esc(x.amount0_normalized ?? (x.amount0_in_normalized != null ? x.amount0_in_normalized + ' in / ' + x.amount0_out_normalized + ' out' : (x.amount0_raw ?? (x.amount0_in_raw + ' in / ' + x.amount0_out_raw + ' out')))), esc(x.amount1_normalized ?? (x.amount1_in_normalized != null ? x.amount1_in_normalized + ' in / ' + x.amount1_out_normalized + ' out' : (x.amount1_raw ?? (x.amount1_in_raw + ' in / ' + x.amount1_out_raw + ' out')))), esc(x.tick ?? '—')])) : '') +
      (defiLiquidityFlow ? `<div class="notice"><b>Uniswap V4 liquidity modification evidence:</b> ${defiLiquidityFlow.modify_liquidity_event_count} event(s): ${defiLiquidityFlow.liquidity_added_count} positive delta, ${defiLiquidityFlow.liquidity_removed_count} negative delta, ${defiLiquidityFlow.zero_delta_count} zero delta; ${defiLiquidityFlow.malformed_event_count} malformed event(s) skipped. ${defiLiquidityFlow.truncated ? 'Receipt log/output safety limit reached.' : ''}<p class="hint">${esc(defiLiquidityFlow.coverage_note)}</p></div>` : '') +
      (defiLiquidityEvents.length ? table(['Event', 'Pool manager', 'Pool ID', 'Sender', 'Tick range', 'Liquidity delta (raw)', 'Action', 'Salt'], defiLiquidityEvents.map(x => [esc(x.event_type), addrLink(network, x.pool_manager, x.pool_manager), esc(x.pool_id), addrLink(network, x.sender), esc(x.tick_lower + ' – ' + x.tick_upper), esc(x.liquidity_delta_raw), esc(x.liquidity_action), esc(x.salt)])) : '') +
      (defiPoolInitializationFlow ? `<div class="notice"><b>Uniswap V4 pool initialization evidence:</b> ${defiPoolInitializationFlow.pool_initialization_count} pool(s) initialized; ${defiPoolInitializationFlow.malformed_event_count} malformed event(s) skipped. ${defiPoolInitializationFlow.truncated ? 'Receipt log/output safety limit reached.' : ''}<p class="hint">${esc(defiPoolInitializationFlow.coverage_note)}</p></div>` : '') +
      (defiPoolInitializations.length ? table(['Pool manager', 'Pool ID', 'Currency 0', 'Currency 1', 'Fee (raw)', 'Tick spacing', 'Hooks', 'Initial sqrtPriceX96', 'Initial tick'], defiPoolInitializations.map(x => [addrLink(network, x.pool_manager, x.pool_manager), esc(x.pool_id), x.currency0 === '0x0000000000000000000000000000000000000000' ? 'Native' : addrLink(network, x.currency0, x.currency0), x.currency1 === '0x0000000000000000000000000000000000000000' ? 'Native' : addrLink(network, x.currency1, x.currency1), esc(x.fee_raw), esc(x.tick_spacing), x.hooks === '0x0000000000000000000000000000000000000000' ? 'None' : addrLink(network, x.hooks, x.hooks), esc(x.sqrt_price_x96_raw), esc(x.tick)])) : '') +
      (balancerLiquidityFlow ? `<div class="notice"><b>Balancer V2 liquidity evidence:</b> ${balancerLiquidityFlow.pool_balance_changed_event_count} PoolBalanceChanged event(s), ${balancerLiquidityFlow.pool_balance_changed_row_count} token delta row(s), ${balancerLiquidityFlow.pool_balance_managed_event_count} PoolBalanceManaged event(s); ${balancerLiquidityFlow.deposit_row_count} positive delta(s), ${balancerLiquidityFlow.withdrawal_row_count} negative delta(s), ${balancerLiquidityFlow.malformed_event_count} malformed event(s) skipped. ${balancerLiquidityFlow.truncated ? 'Receipt log or decoded-item safety limit reached.' : ''}<p class="hint">${esc(balancerLiquidityFlow.coverage_note)}</p></div>` : '') +
      (balancerLiquidityEvents.length ? table(['Event', 'Vault', 'Pool ID', 'Provider / manager', 'Token', 'Raw delta / cash delta', 'Protocol fee / managed delta', 'Action', 'Log'], balancerLiquidityEvents.map(x => [esc(x.event_type), addrLink(network, x.vault, x.vault), esc(x.pool_id), addrLink(network, x.liquidity_provider || x.asset_manager), addrLink(network, x.token_address), esc(x.delta_raw ?? x.cash_delta_raw), esc(x.protocol_fee_raw ?? x.managed_delta_raw), esc(x.liquidity_action || 'asset-manager update'), esc(x.log_index ?? '—')])) : '') +
      (lendingFlow ? `<div class="notice"><b>Lending / liquidation event evidence:</b> ${lendingFlow.supply_count} Aave supply, ${lendingFlow.withdraw_count} Aave withdraw, ${lendingFlow.borrow_count} Aave borrow, ${lendingFlow.repay_count} Aave repay, ${lendingFlow.liquidation_count} Aave liquidation; ${lendingFlow.compound_event_count || 0} Compound V3-compatible event(s) (supply ${lendingFlow.compound_supply_count || 0}, withdraw ${lendingFlow.compound_withdraw_count || 0}, collateral supply ${lendingFlow.compound_supply_collateral_count || 0}, collateral withdraw ${lendingFlow.compound_withdraw_collateral_count || 0}, debt absorption ${lendingFlow.compound_absorb_debt_count || 0}, collateral absorption ${lendingFlow.compound_absorb_collateral_count || 0}); ${lendingFlow.malformed_event_count} malformed event(s) skipped. ${lendingFlow.truncated ? 'Receipt log/output safety limit reached.' : ''}<p class="hint">${esc(lendingFlow.coverage_note)}</p></div>` : '') +
      (lendingAssetMetadata ? `<p class="hint">Reserve decimals: ${lendingAssetMetadata.available_event_count} event(s) fully normalized, ${lendingAssetMetadata.partial_event_count} partial, ${lendingAssetMetadata.unavailable_event_count} unavailable; ${lendingAssetMetadata.metadata_truncated ? 'asset inspection limit reached' : 'within asset limit'}. Comet baseToken getters: ${lendingAssetMetadata.inspected_base_pool_count || 0} inspected, ${lendingAssetMetadata.base_pool_resolution_unavailable_count || 0} unavailable, ${lendingAssetMetadata.base_pool_truncated ? 'pool limit reached' : 'within pool limit'}. ${esc(lendingAssetMetadata.coverage_note)}</p>` : '') +
      (lendingEvents.length ? table(['Event', 'Event contract', 'Reserve / collateral', 'User / borrower', 'Counterparty', 'Amount (normalized when decimals available)', 'Protocol-reported value (raw)'], lendingEvents.map(x => {
        const asset = x.reserve_address ? addrLink(network, x.reserve_address) : x.asset_address ? addrLink(network, x.asset_address) : x.base_asset_address ? addrLink(network, x.base_asset_address) : x.collateral_asset_address && x.debt_asset_address ? 'Debt ' + addrLink(network, x.debt_asset_address) + ' / Collateral ' + addrLink(network, x.collateral_asset_address) : x.base_asset_resolution_status === 'unavailable' ? 'Base asset unresolved' : x.base_asset_resolution_status === 'not_inspected_limit' ? 'Base asset lookup limit' : 'Base asset not emitted';
        const user = x.user ? addrLink(network, x.user) : x.borrower ? addrLink(network, x.borrower) : x.from_address ? addrLink(network, x.from_address) : '—';
        const counterparty = addrLink(network, x.on_behalf_of || x.recipient || x.repayer || x.liquidator || x.to_address || x.absorber);
        const amount = x.amount_normalized != null ? x.amount_normalized + ' (raw ' + (x.amount_raw || x.collateral_absorbed_raw) + ')' : x.amount_raw != null ? x.amount_raw + ' raw' : x.collateral_absorbed_raw != null ? x.collateral_absorbed_raw + ' raw' : x.debt_to_cover_raw != null ? 'Debt ' + (x.debt_to_cover_normalized != null ? x.debt_to_cover_normalized + ' (raw ' + x.debt_to_cover_raw + ')' : x.debt_to_cover_raw + ' raw') + ' / collateral ' + (x.liquidated_collateral_normalized != null ? x.liquidated_collateral_normalized + ' (raw ' + x.liquidated_collateral_raw + ')' : x.liquidated_collateral_raw + ' raw') : x.base_paid_out_normalized != null ? x.base_paid_out_normalized + ' (raw ' + x.base_paid_out_raw + ')' : x.base_paid_out_raw != null ? x.base_paid_out_raw + ' raw' : '—';
        return [esc(x.event_type + ' · ' + x.event_shape), addrLink(network, x.pool_contract, x.pool_contract), asset, user, counterparty, esc(amount), x.reported_value_raw != null ? esc(x.reported_value_raw) : '—'];
      })) : '') +
      (vaultFlow ? `<div class="notice"><b>ERC-4626-compatible vault evidence:</b> ${vaultFlow.deposit_count} deposit event(s), ${vaultFlow.withdraw_count} withdrawal event(s), ${vaultFlow.malformed_event_count} malformed event(s) skipped. ${vaultFlow.truncated ? 'Receipt log/output safety limit reached.' : ''}<p class="hint">${esc(vaultFlow.coverage_note)}</p></div>` : '') +
      (vaultAssetMetadata ? `<p class="hint">Vault metadata at transaction block: ${vaultAssetMetadata.available_vault_count} complete, ${vaultAssetMetadata.partial_vault_count} partial, ${vaultAssetMetadata.unavailable_vault_count} unavailable; ${vaultAssetMetadata.metadata_truncated ? 'vault inspection limit reached' : 'within vault limit'}. ${esc(vaultAssetMetadata.coverage_note)}</p>` : '') +
      (vaultEvents.length ? table(['Event', 'Vault contract', 'Underlying asset', 'Sender', 'Owner', 'Receiver', 'Assets', 'Shares', 'Metadata', 'Log'], vaultEvents.map(x => [
        esc(x.event_type + ' · ' + x.event_shape), addrLink(network, x.vault_contract, x.vault_contract),
        x.asset_address ? addrLink(network, x.asset_address, x.asset_address) : 'Unknown',
        addrLink(network, x.sender), addrLink(network, x.owner), addrLink(network, x.receiver),
        esc(x.assets_normalized != null ? x.assets_normalized + ' (raw ' + x.assets_raw + ')' : x.assets_raw + ' raw'),
        esc(x.shares_normalized != null ? x.shares_normalized + ' (raw ' + x.shares_raw + ')' : x.shares_raw + ' raw'),
        esc(x.metadata_status || 'not checked'), esc(x.log_index ?? '—')
      ])) : '') +
      (evidenceIndex ? `<section class="notice"><b>Unified transaction evidence index</b><p class="hint">${esc(evidenceIndex.interpretation)}</p><p><b>${evidenceIndex.summary.asset_movement_count}</b> asset movement(s) · <b>${evidenceIndex.summary.permission_event_count}</b> permission event(s) · <b>${evidenceIndex.summary.dex_event_count}</b> DEX event(s) · <b>${evidenceIndex.summary.dex_liquidity_event_count || 0}</b> liquidity event(s) · <b>${evidenceIndex.summary.dex_pool_initialization_count || 0}</b> pool initialization(s) · <b>${evidenceIndex.summary.lending_event_count}</b> lending/liquidation event(s) · <b>${evidenceIndex.summary.bridge_message_event_count || 0}</b> bridge message event(s)</p>${table(['Evidence section', 'Decoded', 'Malformed', 'Logs scanned', 'Truncated', 'Coverage'], evidenceIndex.coverage.map(x => [esc(x.section), esc(x.decoded_count), esc(x.malformed_event_count), esc(x.scanned_log_count ?? '—'), esc(x.truncated ? 'Yes' : 'No'), esc(x.status)]))}</section>` : '') +
      (evidenceIndex && evidenceIndex.asset_movements.length ? table(['Movement', 'Standard', 'Contract', 'From', 'To', 'Asset / token ID', 'Amount / quantity', 'Log', 'Source'], evidenceIndex.asset_movements.map(x => [
        esc(x.movement_type), esc(x.asset_standard || '—'), x.contract_address ? addrLink(network, x.contract_address, x.contract_address) : '—',
        x.from_address ? addrLink(network, x.from_address) : '—', x.to_address ? addrLink(network, x.to_address) : '—',
        esc(x.token_id != null ? 'Token #' + x.token_id : (x.asset || '—')),
        esc(x.amount_display != null ? x.amount_display : (x.quantity_raw != null ? x.quantity_raw + ' raw' : (x.amount_raw != null ? x.amount_raw + ' raw' : '—'))),
        esc(x.event_index ?? '—'), esc(x.evidence_source)
      ])) : '') +
      (evidenceIndex && evidenceIndex.protocol_events.length ? table(['Protocol evidence', 'Contract / manager', 'Pool ID / tick range', 'Pool currencies', 'Participants', 'Observed state / raw value', 'Log', 'Limitations'], evidenceIndex.protocol_events.map(x => [
        esc(x.event_type + (x.event_shape ? ' · ' + x.event_shape : '')),
        x.contract_address ? addrLink(network, x.contract_address, x.contract_address) : '—',
        esc(x.pool_id ? x.pool_id + (x.tick_lower != null ? ' · ' + x.tick_lower + '–' + x.tick_upper : '') : '—'),
        esc([x.currency0, x.currency1].filter(Boolean).map(a => a === '0x0000000000000000000000000000000000000000' ? 'Native' : a).join(' / ') || '—'),
        x.participants.map(a => addrLink(network, a)).join(', '),
        esc([x.state, x.raw_value != null ? 'raw ' + x.raw_value : null, x.fee_raw != null ? 'fee ' + x.fee_raw : null, x.tick_spacing != null ? 'spacing ' + x.tick_spacing : null, Object.keys(x.amounts_raw || {}).map(k => k + ': ' + x.amounts_raw[k]).join(', ') || null].filter(Boolean).join(' · ') || '—'),
        esc(x.event_index ?? '—'), esc(x.limitations)
      ])) : '') +
      (t.incident_matches && t.incident_matches.length ? `<section class="notice"><b>Reviewed incident intelligence matches</b><p class="hint">Only Super Admin-accepted community reports are shown. Review linked on-chain evidence; acceptance is not proof of every narrative detail.</p>${table(['Incident type', 'Match', 'Address', 'Transaction', 'Sources'], t.incident_matches.map(x => [esc(x.scam_type), esc(x.match_type), addrLink(network, x.address), x.tx_hash ? esc(short(x.tx_hash)) : '—', (x.evidence_urls || []).map(url => '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">Source</a>').join(', ') || '—']))}</section>` : '') +
      (t.inputs ? '<p class="hint">UTXO inputs: ' + t.inputs.map(i => esc(short(i.address)) + ' ' + esc(i.amount)).join(', ') + '</p>' : '');
    $('txParties').innerHTML = table(['Address', 'Sanctions', 'Labels'], t.parties.map(p => [addrLink(network, p.address, p.address), `<span class="${sancClass(p.sanctions)}">${esc(p.sanctions)}</span>`, esc(p.labels.map(l => l.label).join(', ') || '—')]));
    $('txRiskText').textContent = (t.risk.explanation || '') + ' ' + (t.risk.disclaimer || '');
    $('txRaw').textContent = JSON.stringify(t, null, 2); $('txRaw').classList.add('hidden');
  } catch (err) { msg($('txMessage'), err.message, 'error'); $('txResult').classList.add('hidden'); }
  finally { $('txLookup').disabled = false; }
}
$('txContractBtn').addEventListener('click', async () => {
  if (!TX) return;
  const address = TX.contract_created || TX.to;
  if (!address) return;
  const button = $('txContractBtn'), panel = $('txContract');
  button.disabled = true; button.textContent = 'Inspecting…';
  panel.innerHTML = '<p class="hint">Reading latest runtime bytecode and EIP-1967 proxy storage slots…</p>';
  try {
    const d = await api(`/api/v1/intel/contract/${encodeURIComponent(TX.network)}/${encodeURIComponent(address)}`);
    if (!d.is_contract) {
      panel.innerHTML = '<div class="notice">No runtime bytecode was returned for this address at the latest block. It is not identified as a deployed contract by this check.</div>';
      return;
    }
    const p = d.proxy || {}, m = d.metadata || {};
    const rows = [
      ['Address', addrLink(TX.network, d.address, d.address)],
      ['Runtime bytecode', esc(d.code_bytes) + ' bytes'],
      ['Runtime SHA-256', '<span class="mono">' + esc(d.code_sha256 || '—') + '</span>'],
      ['Proxy detected', p.detected ? 'Yes' : 'No standardized proxy pattern detected'],
      ['Proxy pattern', esc(p.kind || '—')],
      ['Implementation', p.implementation ? addrLink(TX.network, p.implementation, p.implementation) : '—'],
      ['Proxy admin', p.admin ? addrLink(TX.network, p.admin, p.admin) : '—'],
      ['Beacon', p.beacon ? addrLink(TX.network, p.beacon, p.beacon) : '—'],
      ['Implementation code', p.implementation_code_bytes == null ? 'Unavailable' : esc(p.implementation_code_bytes) + ' bytes'],
      ['Token name / symbol', esc([m.name, m.symbol].filter(Boolean).join(' / ') || 'Unavailable')],
      ['Decimals', m.decimals == null ? 'Unknown' : esc(m.decimals)],
      ['Total supply (raw)', m.total_supply_raw == null ? 'Unavailable' : esc(m.total_supply_raw)]
    ];
    panel.innerHTML = table(['Evidence', 'Result'], rows.map(([k, v]) => [esc(k), v])) +
      `<p class="hint">${esc(d.metadata_note || '')}</p><p class="hint">Source: ${esc(d.source)} · Retrieved: ${esc(fmtTime(d.retrieved_at))}</p>` +
      (d.limitations || []).map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
  } catch (err) {
    panel.innerHTML = `<div class="message error">${esc(err.message)}</div>`;
  } finally {
    button.disabled = false; button.textContent = 'Inspect contract';
  }
});
$('txRawBtn').addEventListener('click', () => $('txRaw').classList.toggle('hidden'));
$('txToCase').addEventListener('click', () => TX && addReferenceToCase('transaction_hash', TX.network + ' transaction', TX.tx_hash, `Status ${TX.status}; ${TX.transfers.length} transfers; risk ${TX.risk.band}`));
$('txBalanceDeltaBtn').addEventListener('click', async () => {
  if (!TX) return;
  const button = $('txBalanceDeltaBtn'), panel = $('txBalanceDelta');
  button.disabled = true; button.textContent = 'Calculating…';
  panel.innerHTML = '<p class="hint">Requesting transaction-scoped pre/post state diff from the configured RPC provider…</p>';
  try {
    const d = await api(`/api/v1/intel/tx/${encodeURIComponent(TX.network)}/${encodeURIComponent(TX.tx_hash)}/balance-delta`);
    const rows = d.accounts.map(a => [
      addrLink(TX.network, a.address, a.address),
      a.role ? esc(a.role) : '—',
      a.pre_balance_native == null ? 'Unknown' : esc(a.pre_balance_native),
      a.post_balance_native == null ? 'Unknown' : esc(a.post_balance_native),
      a.balance_delta_native == null ? '<span class="hint">Unknown (field not supplied)</span>' : esc(a.balance_delta_native)
    ]);
    panel.innerHTML = `<div class="kv"><div><small>Accounts with reported changes</small><b>${d.account_count}</b></div><div><small>Execution fee</small><b>${d.execution_fee_native == null ? 'Unavailable' : esc(d.execution_fee_native) + ' ' + esc(TX.fee_asset || '')}</b></div><div><small>Sender delta excluding execution fee</small><b>${d.sender_balance_delta_excluding_execution_fee_native == null ? 'Unavailable' : esc(d.sender_balance_delta_excluding_execution_fee_native)}</b></div><div><small>Coverage</small><b>${d.truncated ? 'Truncated' : 'Within account limit'}</b></div></div>` +
      table(['Address', 'Role', 'Pre-balance', 'Post-balance', 'Balance delta'], rows) +
      `<p class="hint">Source: ${esc(d.source)} · Retrieved: ${esc(fmtTime(d.retrieved_at))}</p><p class="hint">${esc(d.fee_note)}</p>` +
      d.limitations.map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
  } catch (err) {
    panel.innerHTML = `<div class="message error">${esc(err.message)}</div><p class="hint">Provider support for prestateTracer diffMode is required. A missing trace is not evidence of zero balance change.</p>`;
  } finally {
    button.disabled = false; button.textContent = 'Calculate balance deltas';
  }
});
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
      c.gas_used,
      esc(c.method_id || '—'),
      esc(c.error || c.revert_reason || '—')
    ]);
    panel.innerHTML = `<p><b>${d.call_count}</b> call frame(s) · <b>${d.internal_transfer_count}</b> internal native-value movement(s) · ${d.truncated ? '<b>Truncated by safety limits</b>' : 'Within trace limits'}</p>` +
      `<div class="kv"><div><small>Receipt gas used</small><b>${d.receipt_gas_used == null ? 'Unavailable' : Number(d.receipt_gas_used).toLocaleString()}</b></div><div><small>Transaction fee</small><b>${d.transaction_fee_native == null ? 'Unavailable' : esc(d.transaction_fee_native) + ' ' + esc(TX.fee_asset || '')}</b></div></div>` +
      (d.gas_profile?.length ? '<h3 style="font-size:14px;margin-top:14px">Highest gas-reported call frames</h3>' + table(['Frame', 'Parent', 'Depth', 'Type', 'Contract', 'Method', 'Gas used'], d.gas_profile.map(x => [x.index, x.parent_index == null ? '—' : x.parent_index, x.depth, esc(x.type), addrLink(TX.network, x.to), esc(x.method_id || '—'), Number(x.gas_used).toLocaleString()])) + `<p class="hint">${esc(d.gas_profile_note)}</p>` : '') +
      table(['#', 'Parent', 'Depth', 'Type', 'From', 'To', 'Native value', 'Gas used', 'Method', 'Error / revert'], rows) +
      (d.internal_transfers.length ? '<h3 style="font-size:14px;margin-top:14px">Internal native-value movements</h3>' +
        table(['From', 'To', 'Amount', 'Call type', 'Method'], d.internal_transfers.map(x => [addrLink(TX.network, x.from_address), addrLink(TX.network, x.to_address), esc(x.amount), esc(x.type), esc(x.method_id || '—')])) : '') +
      `<p class="hint">Source: ${esc(d.source)} · Retrieved: ${esc(fmtTime(d.retrieved_at))}</p>` +
      d.limitations.map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
  } catch (err) {
    panel.innerHTML = `<div class="message error">${esc(err.message)}</div><p class="hint">A provider may disable debug tracing. No trace result does not mean no internal calls occurred.</p>`;
  } finally {
    button.disabled = false; button.textContent = 'Trace execution';
  }
});

// ------------------------------------------------------------------ graph
const G = {network: null, seed: null, nodes: new Map(), edges: [], view: {x: 0, y: 0, k: 1}, selected: null, highlight: new Set(), direction: 'forward', trace: null};
function mergeTrace(t, parentAddr) {
  G.network = t.network; G.trace = t;
  t.nodes.forEach(n => { const ex = G.nodes.get(n.address);
    if (!ex) G.nodes.set(n.address, {...n, parent: n.address === t.seed ? (parentAddr ?? null) : (parentAddr || t.seed), hop: parentAddr ? (G.nodes.get(parentAddr)?.hop || 0) + n.hop : n.hop});
    else Object.assign(ex, {labels: n.labels, sanctions: n.sanctions, flagged: n.flagged}); });
  const keys = new Set(G.edges.map(e => e.tx_hash + e.from + e.to + e.asset));
  t.edges.forEach(e => { if (!keys.has(e.tx_hash + e.from + e.to + e.asset)) G.edges.push(e); });
}
$('traceForm').addEventListener('submit', async e => {
  e.preventDefault();
  const body = {network: $('trNetwork').value, seed: $('trSeed').value.trim(), direction: $('trDir').value, max_hops: Number($('trHops').value),
    max_addresses: Number($('trMax').value), asset: $('trAsset').value.trim() || null, min_amount: $('trMin').value.trim() || null,
    date_from: $('trFrom').value || null, date_to: $('trTo').value ? $('trTo').value + 'T23:59:59' : null, target: $('trTarget').value.trim() || null};
  $('trGo').disabled = true; msg($('traceMessage'), 'Tracing… each hop queries the source, this can take up to a minute.', '');
  try {
    const t = await api('/api/v1/intel/trace', {method: 'POST', body: JSON.stringify(body)});
    G.nodes = new Map(); G.edges = []; G.seed = t.seed; G.direction = t.direction; G.highlight = new Set(); mergeTrace(t, null);
    $('traceMessage').classList.add('hidden'); renderGraph(true); renderTraceTables(t);
    if (t.target) notify(t.target_found ? 'Path to target found and highlighted' : 'No path to the target within the traced hops', t.target_found ? 'success' : 'error');
    if (t.path_to_target) highlightPath(t.path_to_target);
  } catch (err) { msg($('traceMessage'), err.message, 'error'); } finally { $('trGo').disabled = false; }
});
function renderTraceTables(t) {
  $('gExposure').innerHTML = t.exposures.length ? table(['Address', 'Exposure', 'Hop', 'Reason', 'Path'], t.exposures.map(x => [addrLink(G.network, x.address), `<span class="badge b-bad">${esc(x.exposure)}</span>`, x.hop, esc(x.sanctions + (x.labels.length ? ' · ' + x.labels.join(', ') : '')), esc((x.path || []).map(short).join(' → '))]))
    : `<p class="hint">No sanctioned or high-risk-labelled address reached${t.summary.sanctions_dataset ? '' : ' (no sanctions dataset loaded — screening incomplete)'}. No match does not mean safe.</p>`;
  const cp = t.completeness;
  $('gGapBadge').textContent = cp ? `${cp.gap_count} gap(s)` : '—'; $('gGapBadge').className = 'badge ' + (cp && cp.gap_count ? 'b-warn' : 'b-ok');
  $('gGaps').innerHTML = !cp ? '<p class="hint">Gap check is available for new traces.</p>' :
    (cp.gaps.length ? cp.gaps.map(g => `<details class="ind ${g.severity === 'important' ? 'on' : ''}"><summary>${g.severity === 'important' ? '⚠ ' : 'ⓘ '}${esc(g.title)}</summary>` +
      `<p>${esc(g.detail)}</p><p><b>Suggested next step:</b> ${esc(g.suggested_next_step)}</p>` +
      (g.addresses.length ? `<p><b>Addresses:</b> ${g.addresses.map(a => addrLink(G.network, a)).join(', ')}</p>` : '') + '</details>').join('')
      : '<div class="empty">None of the checks found a gap.</div>') + `<p class="hint">${esc(cp.notice)}</p>`;
  const s = t.summary;
  $('gSummary').innerHTML = `<div class="kv" style="grid-template-columns:repeat(2,1fr)"><div><small>Addresses</small><b>${s.addresses}</b></div><div><small>Transfers</small><b>${s.transfers}</b></div><div><small>Expanded</small><b>${s.expanded}</b></div><div><small>Truncated</small><b>${s.truncated ? 'Yes' : 'No'}</b></div></div>` +
    (t.errors.length ? `<div class="message error">${t.errors.length} address(es) could not be queried: ${esc(t.errors[0].error)}</div>` : '') + t.limitations.map(l => `<p class="hint">• ${esc(l)}</p>`).join('');
  $('gEdges').innerHTML = table(['Hop', 'From', 'To', 'Asset', 'Amount', 'Time', 'Transaction'], G.edges.map(e => [e.hop, addrLink(G.network, e.from), addrLink(G.network, e.to), esc(e.asset), esc(e.amount), esc(fmtTime(e.timestamp)), txLink(G.network, e.tx_hash)]));
  const assets = [...new Set(G.edges.map(e => e.asset))];
  $('gAsset').innerHTML = '<option value="">All assets</option>' + assets.map(a => `<option>${esc(a)}</option>`).join('');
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
  let out = '<defs><marker id="arrow" viewBox="0 0 10 10" refX="22" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="#5d7ea3"/></marker></defs>';
  edges.forEach((e, i) => { const a = G.nodes.get(e.from), b = G.nodes.get(e.to); if (!a || !b) return;
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2 - 18;
    const hl = G.highlight.has(e.from) && G.highlight.has(e.to);
    out += `<path class="gedge ${hl ? 'hl' : ''} ${G.highlight.size && !hl ? 'dim' : ''}" d="M${a.x},${a.y} Q${mx},${my} ${b.x},${b.y}" marker-end="url(#arrow)"><title>${esc(e.amount + ' ' + e.asset + ' · ' + (e.timestamp || '') + ' · ' + e.tx_hash)}</title></path>`; });
  G.nodes.forEach((n, a) => { if (!shown.has(a)) return;
    const fill = a === G.seed ? '#153e43' : n.flagged ? '#5a1f2c' : (n.labels || []).length ? '#44361e' : '#172f49';
    const stroke = a === G.seed ? '#4fe0b3' : n.flagged ? '#ff8fa3' : (n.labels || []).length ? '#f5c66d' : '#46c6d6';
    const match = q && a.toLowerCase().includes(q);
    const cls = `gnode ${G.highlight.has(a) || match ? 'hl' : ''} ${(G.highlight.size && !G.highlight.has(a)) || (q && !match) ? 'dim' : ''}`;
    out += `<g class="${cls}" data-node="${esc(a)}" transform="translate(${n.x},${n.y})"><circle r="${a === G.seed ? 18 : 13}" fill="${fill}" stroke="${stroke}"></circle><text y="30" text-anchor="middle">${esc(short(a))}</text>${n.flagged ? '<text y="4" text-anchor="middle" style="font-weight:800">!</text>' : ''}</g>`; });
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
  svg.addEventListener('click', e => { const g = e.target.closest('[data-node]'); if (g) selectNode(g.dataset.node); });
})();
function selectNode(a) {
  const n = G.nodes.get(a); G.selected = a; const p = $('nodePanel'); p.classList.remove('hidden');
  const inE = G.edges.filter(e => e.to === a).length, outE = G.edges.filter(e => e.from === a).length;
  p.innerHTML = `<b class="mono">${esc(a)}</b><p>Hop ${n.hop} · in ${inE} / out ${outE}${n.history_complete === false ? ' · partial history' : ''}</p>
    <p><span class="${sancClass(n.sanctions)}">${esc(n.sanctions || '—')}</span></p>${(n.labels || []).map(l => `<div class="ind">${esc(l.label)}<br><span class="hint">${esc(l.classification)} · ${esc(l.source)}</span></div>`).join('')}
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
$('gJson').addEventListener('click', () => G.seed && download('amlpro-graph.json', JSON.stringify({network: G.network, seed: G.seed, nodes: [...G.nodes.values()], edges: G.edges, exported_at: new Date().toISOString()}, null, 2), 'application/json'));
$('gPng').addEventListener('click', () => {
  if (!G.seed) return; const svg = $('graphSvg').cloneNode(true); const w = $('graphWrap').clientWidth, h = $('graphWrap').clientHeight;
  svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg'); svg.setAttribute('width', w); svg.setAttribute('height', h);
  const style = document.createElementNS('http://www.w3.org/2000/svg', 'style');
  style.textContent = '.gedge{stroke:#5d7ea3;stroke-width:1.4;fill:none}.gnode text{fill:#dcecff;font:10px sans-serif}.gnode circle{stroke-width:2}.hl circle,.gedge.hl{stroke:#ffd166}.dim{opacity:.18}';
  svg.insertBefore(style, svg.firstChild);
  const img = new Image(); img.onload = () => { const c = document.createElement('canvas'); c.width = w; c.height = h; const ctx = c.getContext('2d'); ctx.fillStyle = '#0b1728'; ctx.fillRect(0, 0, w, h); ctx.drawImage(img, 0, 0);
    c.toBlob(b => { const u = URL.createObjectURL(b); const a = document.createElement('a'); a.href = u; a.download = 'amlpro-graph.png'; a.click(); URL.revokeObjectURL(u); }); };
  img.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(new XMLSerializer().serializeToString(svg))));
});
$('gSave').addEventListener('click', async () => {
  if (!G.seed) return; const title = prompt('Save graph as investigation', `Fund flow ${netName(G.network)} ${short(G.seed)}`); if (!title) return;
  try { const r = await api('/api/v1/workspace/investigations', {method: 'POST', body: JSON.stringify({title, network: G.network, address: G.seed,
    graph: {nodes: [...G.nodes.values()], edges: G.edges, direction: G.direction}, snapshot: {trace_summary: G.trace?.summary, exposures: G.trace?.exposures}})});
    notify('Saved as ' + r.id, 'success'); } catch (e) { notify(e.message, 'error'); }
});
function loadGraph(network, graph) {
  G.network = network; G.nodes = new Map(graph.nodes.map(n => [n.address, n])); G.edges = graph.edges; G.direction = graph.direction || 'forward';
  G.seed = (graph.nodes.find(n => n.role === 'seed') || graph.nodes[0]).address; G.highlight = new Set();
  location.hash = '#graph'; setTimeout(() => { renderGraph(true); renderTraceTables({network, seed: G.seed, direction: G.direction, exposures: [], summary: {addresses: G.nodes.size, transfers: G.edges.length, expanded: '-', truncated: '-', sanctions_dataset: true}, errors: [], limitations: ['Loaded from a saved investigation snapshot.'], generated_at: null}); }, 50);
}

$('txSimulateBtn').addEventListener('click', async () => {
  if (!TX) return;
  const button = $('txSimulateBtn'), panel = $('txSimulation');
  button.disabled = true; button.textContent = 'Simulating…';
  panel.innerHTML = '<p class="hint">Running read-only eth_call and optional gas estimation against the latest state…</p>';
  try {
    const d = await api(`/api/v1/intel/tx/${encodeURIComponent(TX.network)}/${encodeURIComponent(TX.tx_hash)}/simulate`, {method: 'POST'});
    const statusClass = d.status === 'success' ? 'b-ok' : d.status === 'reverted' ? 'b-bad' : 'b-warn';
    panel.innerHTML = `<p><b>Simulation status:</b> <span class="badge ${statusClass}">${esc(d.status)}</span></p>` +
      table(['Field', 'Value'], [
        ['State reference', d.state_reference || '—'],
        ['Simulation block', d.simulation_block == null ? '—' : Number(d.simulation_block).toLocaleString()],
        ['Original transaction block', d.original_transaction_block == null ? '—' : Number(d.original_transaction_block).toLocaleString()],
        ['From', d.from_address ? addrLink(TX.network, d.from_address) : '—'],
        ['To', d.to_address ? addrLink(TX.network, d.to_address) : '—'],
        ['Value', d.value_native == null ? '—' : esc(d.value_native) + ' ' + esc(NET_BY[TX.network]?.symbol || '')],
        ['Input size', d.input_bytes == null ? '—' : d.input_bytes + ' bytes (not displayed)'],
        ['Call output size', d.call_output_bytes == null ? 'Unavailable' : d.call_output_bytes + ' bytes (not displayed)'],
        ['Gas estimate', d.gas_estimate == null ? 'Unavailable' : Number(d.gas_estimate).toLocaleString()],
        ['Gas estimate status', d.gas_estimate_status || '—'],
      ]) +
      (d.reason ? `<p class="hint">${esc(d.reason)}</p>` : '') +
      (d.call_trace?.available ? `<h3 style="font-size:14px;margin-top:14px">Provider call trace</h3><p class="hint">${d.call_trace.call_count} call frame(s), ${d.call_trace.internal_transfer_count} internal native movement(s). ${d.call_trace.truncated ? 'Trace reached its depth or frame cap.' : 'Within trace limits.'}</p>` +
        table(['#', 'Depth', 'Type', 'From', 'To', 'Value', 'Gas used', 'Method ID', 'Error'], d.call_trace.calls.map(x => [esc(x.index), esc(x.depth), esc(x.type), x.from ? addrLink(TX.network, x.from) : '—', x.to ? addrLink(TX.network, x.to) : '—', esc(x.value_native), esc(Number(x.gas_used).toLocaleString()), esc(x.method_id || '—'), esc(x.error || x.revert_reason || '—')])) +
        (d.call_trace.internal_transfers.length ? table(['Call #', 'From', 'To', 'Native amount', 'Type'], d.call_trace.internal_transfers.map(x => [esc(x.call_index), addrLink(TX.network, x.from_address), addrLink(TX.network, x.to_address), esc(x.amount), esc(x.type)])) : '')
       : `<p class="hint">Call trace: ${esc(d.call_trace_status || 'unavailable')}. ${esc(d.call_trace?.reason || 'Provider tracing may not be enabled.')}</p>`) +
      d.limitations.map(x => `<p class="hint">• ${esc(x)}</p>`).join('');
  } catch (err) {
    panel.innerHTML = `<div class="message error">${esc(err.message)}</div>`;
  } finally {
    button.disabled = false; button.textContent = 'Simulate at latest state';
  }
});

// ------------------------------------------------------------------ cross-chain
$('ccForm').addEventListener('submit', async e => {
  e.preventDefault(); msg($('ccMessage'), 'Retrieving both transactions…', ''); $('ccResult').innerHTML = '';
  try { const r = await api('/api/v1/intel/crosschain', {method: 'POST', body: JSON.stringify({source_network: $('ccSrcNet').value, source_tx: $('ccSrcTx').value.trim(), dest_network: $('ccDstNet').value, dest_tx: $('ccDstTx').value.trim()})});
    $('ccMessage').classList.add('hidden');
    $('ccResult').innerHTML = `<p><b>Correlation confidence:</b> <span class="badge ${r.correlation_confidence === 'High' ? 'b-ok' : r.correlation_confidence === 'Insufficient evidence' ? 'b-Insufficient' : 'b-warn'}">${esc(r.correlation_confidence)}</span></p>` +
      table(['Check', 'Result', 'Detail'], r.checks.map(c => [esc(c.check), esc(c.result), esc(typeof c.detail === 'string' ? c.detail : JSON.stringify(c.detail))])) +
      (r.hyperlane_message_matches?.length ? '<h3 style="font-size:14px;margin-top:14px">Exact Hyperlane message-ID matches</h3>' + table(['Message ID', 'Source mailbox', 'Destination mailbox', 'Source / destination log', 'Evidence'], r.hyperlane_message_matches.map(m => [esc(m.message_id), addrLink($('ccSrcNet').value, m.source_mailbox, m.source_mailbox), addrLink($('ccDstNet').value, m.destination_mailbox, m.destination_mailbox), esc((m.source_log_index ?? '—') + ' / ' + (m.destination_log_index ?? '—')), esc(m.evidence_status)])) : '') +
      (r.nft_candidates?.length ? '<h3 style="font-size:14px;margin-top:14px">NFT movement candidates — unverified</h3>' + table(['Standard', 'Token ID', 'Quantity (raw)', 'Source collection', 'Destination collection', 'Evidence'], r.nft_candidates.map(n => [esc(n.token_standard), esc(n.token_id), esc(n.quantity_raw), addrLink($('ccSrcNet').value, n.source_contract), addrLink($('ccDstNet').value, n.destination_contract), esc(n.evidence_status)])) : '') +
      `<p class="hint">${esc(r.rule)} ${esc(r.limitations)}</p>`; }
  catch (err) { msg($('ccMessage'), err.message, 'error'); }
});

// ------------------------------------------------------------------ watchlist
async function loadWatchlist() {
  const d = await api('/api/v1/workspace/watchlist');
  $('wlTable').innerHTML = table(['Network', 'Address', 'Type', 'Note', 'Last screening', 'Screened at', ''], d.items.map(i => [esc(netName(i.network)), addrLink(i.network, i.address, i.address),
    esc(i.kind), esc(i.note), `<span class="${sancClass(i.last_result)}">${i.alert ? '⚠ ' : ''}${esc(i.last_result || '—')}</span>`, esc(fmtTime(i.last_screened_at)), (i.kind === 'watch' ? `<button class="btn secondary" type="button" data-wlrules="${esc(i.id)}" data-addr="${esc(i.address)}">Monitoring rules</button> ` : '') + `<button class="btn secondary" type="button" data-wlremove="${esc(i.id)}">Remove</button>`]));
}
$('wlTable').addEventListener('click', async e => { const b = e.target.closest('[data-wlremove]'); if (!b) return; await api('/api/v1/workspace/watchlist/' + b.dataset.wlremove, {method: 'DELETE'}).catch(err => notify(err.message, 'error')); loadWatchlist(); });
$('wlForm').addEventListener('submit', async e => { e.preventDefault();
  try { await api('/api/v1/workspace/watchlist', {method: 'POST', body: JSON.stringify({network: $('wlNetwork').value, address: $('wlAddress').value.trim(), note: $('wlNote').value, kind: $('wlKind').value})});
    $('wlForm').reset(); fillNetworkSelect('wlNetwork'); loadWatchlist(); } catch (err) { msg($('wlMessage'), err.message, 'error'); } });
$('wlRescreen').addEventListener('click', async () => { const r = await api('/api/v1/workspace/watchlist/rescreen', {method: 'POST'}).catch(e => notify(e.message, 'error')); if (r) { notify(`${r.screened} screened · ${r.alerts} alerts · ${r.changed.length} changed`, r.alerts ? 'error' : 'success'); loadWatchlist(); } });

// ------------------------------------------------------------------ saved investigations
async function loadInvestigations() {
  const q = $('invSearch').value.trim(); const d = await api('/api/v1/workspace/investigations' + (q ? '?q=' + encodeURIComponent(q) : ''));
  $('invTable').innerHTML = table(['Reference', 'Title', 'Network', 'Address', 'Updated', ''], d.items.map(i => [`<span class="mono">${esc(i.id)}</span>`, esc(i.title), esc(netName(i.network)), i.address ? addrLink(i.network, i.address) : '—', esc(fmtTime(i.updated_at)), `<button class="btn secondary" type="button" data-invopen="${esc(i.id)}">Open</button>`]));
}
$('invSearch').addEventListener('input', () => loadInvestigations().catch(() => {}));
$('invTable').addEventListener('click', async e => {
  const b = e.target.closest('[data-invopen]'); if (!b) return;
  const i = await api('/api/v1/workspace/investigations/' + b.dataset.invopen); const snap = i.snapshot || {};
  $('invDetail').classList.remove('hidden');
  $('invDetail').innerHTML = `<h3>${esc(i.title)} <span class="badge ${i.snapshot_integrity === 'intact' ? 'b-ok' : 'b-bad'}">snapshot ${esc(i.snapshot_integrity)}</span></h3><p class="hint mono">SHA-256 ${esc(i.snapshot_sha256)}</p>` +
    (snap.risk ? `<p>Risk at save: <span class="${badgeClass(snap.risk.band)}">${esc(snap.risk.band)}</span> · Sanctions: ${esc(snap.sanctions?.classification)} · Retrieved ${esc(fmtTime(snap.generated_at))}</p>` : '') +
    `<textarea class="field" id="invNotes" rows="5" style="width:100%">${esc(i.notes)}</textarea><div class="formrow mt"><button class="btn" type="button" data-invact="save" data-id="${esc(i.id)}">Save notes</button>` +
    (i.address ? `<button class="btn secondary" type="button" data-investigate="${esc(i.address)}" data-net="${esc(i.network)}">Re-run investigation</button>` : '') +
    ((i.graph || {}).nodes?.length ? `<button class="btn secondary" type="button" data-invact="graph" data-id="${esc(i.id)}">Open graph</button>` : '') +
    `<button class="btn secondary" type="button" data-invshare="${esc(i.id)}" data-title="${esc(i.title)}">Share…</button><button class="btn secondary" type="button" data-invact="json" data-id="${esc(i.id)}">Download JSON</button><button class="btn secondary" type="button" data-invact="delete" data-id="${esc(i.id)}">Delete</button></div>`;
  $('invDetail').dataset.current = JSON.stringify({id: i.id, network: i.network, graph: i.graph});
  $('invDetail').invData = i;
});
$('invDetail').addEventListener('click', async e => {
  const b = e.target.closest('[data-invact]'); if (!b) return; const i = $('invDetail').invData;
  try {
    if (b.dataset.invact === 'save') { await api('/api/v1/workspace/investigations/' + i.id, {method: 'PATCH', body: JSON.stringify({notes: $('invNotes').value})}); notify('Notes saved', 'success'); }
    if (b.dataset.invact === 'graph') { if (i.graph.kind === 'canvas') openCanvasFromInvestigation(i); else loadGraph(i.network, i.graph); }
    if (b.dataset.invact === 'json') download(i.id + '.json', JSON.stringify(i, null, 2), 'application/json');
    if (b.dataset.invact === 'delete' && confirm('Delete this saved investigation?')) { await api('/api/v1/workspace/investigations/' + i.id, {method: 'DELETE'}); $('invDetail').classList.add('hidden'); loadInvestigations(); }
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
async function loadNetworks() {
  const d = await api('/api/v1/chains'); const live = d.networks.filter(n => n.runtime_status === 'LIVE').length;
  $('ncCaption').textContent = `${d.count} networks · ${live} LIVE · status from real source checks only`;
  const sb = s => `<span class="badge ${s === 'LIVE' ? 'b-ok' : s === 'UNAVAILABLE' || s === 'DEGRADED' ? 'b-bad' : 'b-warn'}">${esc(s)}</span>`;
  $('ncTable').innerHTML = table(['Network', 'Family', 'Implementation', 'Live status', 'Latest block', 'Last check', 'Latency', 'Capabilities', 'Sources', 'Notes'], d.networks.map(n => {
    const h = n.health || {}; return [`<b>${esc(n.name)}</b><br><span class="hint">${esc(n.symbol)}</span>`, esc(n.family), esc(n.implementation_status), sb(n.runtime_status), esc(h.latest_block || '—'), esc(fmtTime(h.checked_at)),
      h.latency_ms ? h.latency_ms + ' ms' : '—', esc(n.capabilities.join(', ')), n.sources.map(s => `<a class="link" href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>`).join('<br>'),
      esc([n.requires_key ? `${n.requires_key.capability} needs ${n.requires_key.env}` : '', n.limitations || '', h.checks ? Object.entries(h.checks).filter(([, v]) => v !== 'ok').map(([k, v]) => k + ': ' + v).join('; ') : ''].filter(Boolean).join(' · ') || '—')]; }));
}
$('ncCheck').addEventListener('click', async () => { $('ncCheck').disabled = true; msg($('ncMessage'), 'Checking all 23 networks against their real sources (about a minute)…', '');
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
    msg($('snResult'), `${r.classification}${r.dataset_available ? '' : ' — WARNING: no sanctions dataset loaded'}` + (r.confirmed.concat(r.potential).map(m => `\n${m.entity_name} (${m.programs.join(', ')})`).join('')) + (r.note ? '\n' + r.note : ''), /Confirmed|Potential/.test(r.classification) ? 'error' : 'success'); }
  catch (err) { msg($('snResult'), err.message, 'error'); } });

// ------------------------------------------------------------------ data transparency
async function loadDataSources() {
  const d = await api('/api/v1/intel/data-sources');
  $('dsTable').innerHTML = table(['Source', 'Category', 'Network', 'Type', 'Terms / licence', 'Coverage', 'Update frequency', 'Last update', 'Status'], d.items.map(s => [s.url ? `<a class="link" href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>` : esc(s.name), esc(s.category), esc(s.network), esc(s.type),
    s.terms && /^https?:/.test(s.terms) ? `<a class="link" href="${esc(s.terms)}" target="_blank" rel="noopener">terms</a>` : esc(s.terms || '—'), esc(s.coverage || s.notes || '—'), esc(s.update_frequency), esc(fmtTime(s.last_update)), esc(s.status)]));
  $('dsMethod').textContent = `${d.statement} Methodology: risk ${d.methodology.risk}, behaviour ${d.methodology.behaviour}. Documents: ${d.methodology.documents.join(', ')}.`;
}
