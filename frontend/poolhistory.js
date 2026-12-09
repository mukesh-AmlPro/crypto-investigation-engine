'use strict';
// Bounded DeFi pool history card on the Explorer utilities page (Phase B A11).
// Networks per protocol mirror the official singleton contracts in backend/app/intel/label_packs/official_defi.json
// (scripts/tests/test_pool_history_ui.cjs checks that they stay in sync).
const POOL_PROTOCOLS = {
  'uniswap-v4': {name: 'Uniswap V4', path: 'v4-pool', networks: ['arbitrum-one', 'avalanche-c', 'base', 'bnb-smart-chain',
    'celo', 'ethereum', 'ink', 'optimism', 'polygon', 'soneium', 'unichain', 'worldchain']},
  'balancer-v2': {name: 'Balancer V2', path: 'balancer-pool', networks: ['arbitrum-one', 'avalanche-c', 'base',
    'bnb-smart-chain', 'ethereum', 'optimism', 'polygon']},
};

function poolHistoryCard() {
  return `<div class="card mt" id="phCard"><div class="sectionhead"><div><h2>DeFi pool history</h2>` +
    `<small>Recent swaps and liquidity changes for one Uniswap V4 or Balancer V2 pool, read only from the protocol's official contract</small></div>` +
    `<span class="badge">READ ONLY</span></div>` +
    `<form id="phForm" class="formrow"><select class="field" id="phProtocol" aria-label="Protocol"></select>` +
    `<select class="field" id="phNet" aria-label="Network"></select>` +
    `<input class="field" id="phPool" placeholder="Pool id (0x + 64 hex)" style="flex:1;min-width:0" maxlength="66" pattern="0x[0-9a-fA-F]{64}" required>` +
    `<select class="field" id="phBlocks" aria-label="Blocks to scan"><option value="2000">2,000 blocks</option>` +
    `<option value="5000" selected>5,000 blocks</option><option value="10000">10,000 blocks</option></select>` +
    `<button class="btn" type="submit" id="phBtn">Read history</button></form><div id="phOut" class="mt" role="status" aria-live="polite"></div></div>`;
}

function fillPoolNetworks() {
  const spec = POOL_PROTOCOLS[$('phProtocol').value] || POOL_PROTOCOLS['uniswap-v4'];
  $('phNet').innerHTML = spec.networks.map(n => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join('');
}

function poolHistoryHtml(d) {
  const range = `blocks ${escapeHtml(d.scanned_from_block)}–${escapeHtml(d.scanned_to_block)}`;
  const status = d.complete_for_range
    ? `<p class="hint">Complete for ${range}.</p>`
    : `<div class="notice">Incomplete: ${range} only${d.truncated ? ', event limit reached' : ''}` +
      `${d.error ? ` · provider said: ${escapeHtml(d.error)}` : ''}. Older activity is not shown.</div>`;
  const rows = (d.events || []).map(ev => {
    const f = ev.fields || {};
    const detail = ev.event === 'PoolBalanceChanged' ? `${escapeHtml(f.direction)} · ${escapeHtml((f.deltas || []).join(', '))}`
      : ev.event === 'Swap' && f.amount_in !== undefined ? `${escapeHtml(f.amount_in)} → ${escapeHtml(f.amount_out)}`
      : ev.event === 'Swap' ? `${escapeHtml(f.amount0)} / ${escapeHtml(f.amount1)}`
      : ev.event === 'ModifyLiquidity' ? `Δ ${escapeHtml(f.liquidity_delta)}` : '';
    return `<tr><td>${escapeHtml(ev.block)}</td><td>${escapeHtml(ev.event)}</td><td>${detail}` +
      `${f.hooks_note ? `<br><small class="hint">${escapeHtml(f.hooks_note)}</small>` : ''}</td>` +
      `<td class="mono">${escapeHtml(ev.tx_hash || '')}</td></tr>`;
  }).join('');
  return status + (rows
    ? `<div class="tablewrap"><table><thead><tr><th>Block</th><th>Event</th><th>Detail (raw units)</th><th>Transaction</th></tr></thead><tbody>${rows}</tbody></table></div>`
    : '<p class="hint">No events for this pool in the scanned range.</p>') +
    `<p class="hint">${escapeHtml(d.pool_manager && d.pool_manager.label || '')} · ${escapeHtml(d.source || '')} · ${escapeHtml(d.retrieved_at || '')}</p>` +
    (d.limitations || []).map(x => `<p class="hint">• ${escapeHtml(x)}</p>`).join('');
}

async function readPoolHistory(event) {
  if (event) event.preventDefault();
  const spec = POOL_PROTOCOLS[$('phProtocol').value];
  const pool = $('phPool').value.trim();
  if (!spec || !/^0x[0-9a-fA-F]{64}$/.test(pool)) {
    $('phOut').innerHTML = '<div class="message error">Enter a pool id: 0x followed by 64 hexadecimal characters.</div>';
    return;
  }
  $('phBtn').disabled = true;
  $('phOut').innerHTML = '<div class="message">Reading pool events…</div>';
  try {
    const d = await api(`/api/v1/intel/defi/${encodeURIComponent($('phNet').value)}/${spec.path}/${pool.toLowerCase()}?blocks=${encodeURIComponent($('phBlocks').value)}`);
    $('phOut').innerHTML = poolHistoryHtml(d);
  } catch (err) {
    $('phOut').innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>`;
  } finally {
    $('phBtn').disabled = false;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const page = document.querySelector('.page[data-page="utilities"]');
  if (!page || document.getElementById('phCard')) return;
  page.insertAdjacentHTML('beforeend', poolHistoryCard());
  $('phProtocol').innerHTML = Object.entries(POOL_PROTOCOLS)
    .map(([id, p]) => `<option value="${escapeHtml(id)}">${escapeHtml(p.name)}</option>`).join('');
  fillPoolNetworks();
  $('phProtocol').addEventListener('change', fillPoolNetworks);
  $('phForm').addEventListener('submit', readPoolHistory);
});
