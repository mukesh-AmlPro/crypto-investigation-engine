'use strict';
// Pending Bitcoin/Litecoin transactions on the wallet page (Phase B A16).
// A snapshot lists the provider's unconfirmed transactions; "Check status" asks for the lifecycle phase and passes
// the inputs seen in the snapshot, so a later replacement (conflicting spend) can still be shown after eviction.

const PENDING_NETWORKS = new Set(['bitcoin', 'litecoin']);
const PENDING_PHASES = {
  CONFIRMED: ['Confirmed', 'live'],
  UNCONFIRMED: ['Unconfirmed (in mempool)', 'plan'],
  REPLACED: ['Replaced by a conflicting spend', 'plan'],
  NOT_FOUND: ['Not found by the provider', 'plan'],
  UNAVAILABLE: ['Provider unavailable: no phase claimed', 'plan'],
};
const pendingState = {network: '', address: '', inputs: new Map(), expected: new Map()};

function pendingCardFor(network, address) {
  pendingState.network = network;
  pendingState.address = address;
  pendingState.inputs.clear();
  pendingState.expected.clear();
  $('wPending').innerHTML = '';
  if (PENDING_NETWORKS.has(network)) $('wPendingCard').classList.remove('hidden');
  else $('wPendingCard').classList.add('hidden');
}

function pendingPhaseHtml(result) {
  const [text, tone] = PENDING_PHASES[result.phase] || [String(result.phase || 'Unknown'), 'plan'];
  let detail = '';
  if (result.phase === 'CONFIRMED') detail = `Block ${escapeHtml(result.block_height)} · ${escapeHtml(result.confirmations ?? '—')} confirmation(s)`;
  if (result.phase === 'REPLACED') {
    const r = result.replacement || {};
    detail = `Input ${escapeHtml(result.conflicting_input)} is now spent by <span class="mono">${escapeHtml(r.txid)}</span>` +
      (r.confirmed ? ` (confirmed in block ${escapeHtml(r.block_height)})` : ' (unconfirmed)');
    if (result.comparison && typeof txReplacementHtml === 'function') detail += txReplacementHtml(result);
  }
  if (result.phase === 'UNAVAILABLE') detail = escapeHtml(result.reason || '');
  return `<span class="tag ${tone}" data-phase="${escapeHtml(result.phase)}">${escapeHtml(text)}</span>` +
    (detail ? `<br><small>${detail}</small>` : '') + (result.note ? `<br><small class="hint">${escapeHtml(result.note)}</small>` : '') +
    `<br><small class="hint">${escapeHtml(result.source || '')} · observed ${escapeHtml(result.observed_at || '')}</small>`;
}

async function loadPending() {
  const {network, address} = pendingState;
  if (!PENDING_NETWORKS.has(network)) return;
  $('wPendingLoad').disabled = true;
  try {
    const d = await api(`/api/v1/intel/pending/${encodeURIComponent(network)}/${encodeURIComponent(address)}`);
    d.transactions.forEach(t => {
      pendingState.inputs.set(t.txid, t.inputs || []);
      const paid = (t.transfers || []).find(x => x.direction === 'in');   // what the investigator saw this wallet receive
      if (paid) pendingState.expected.set(t.txid, {expect_to: address, expect_amount: paid.amount});
    });
    const rows = d.transactions.map(t => {
      const moved = (t.transfers || []).map(x => `${escapeHtml(x.direction || '')} ${escapeHtml(x.amount)} ${escapeHtml(x.asset || '')}`).join('<br>');
      return `<tr><td class="mono">${escapeHtml(t.txid)}</td><td>${moved || '—'}</td><td>${escapeHtml(t.fee ?? '—')}</td>` +
        `<td id="pendingPhase-${escapeHtml(t.txid)}"><button class="btn secondary" type="button" data-lifecycle="${escapeHtml(t.txid)}">Check status</button></td></tr>`;
    }).join('');
    $('wPending').innerHTML = (rows
      ? `<div class="tablewrap"><table><thead><tr><th>Transaction</th><th>Movement</th><th>Fee</th><th>Status</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : '<p class="hint">The provider reports no unconfirmed transactions for this address.</p>') +
      `<p class="hint">${escapeHtml(d.source)} · observed ${escapeHtml(d.observed_at)}${d.complete ? '' : ' · provider limit of 50 reached'}</p>` +
      (d.limitations || []).map(x => `<p class="hint">• ${escapeHtml(x)}</p>`).join('');
  } catch (err) {
    $('wPending').innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>`;
  } finally {
    $('wPendingLoad').disabled = false;
  }
}

async function checkPendingLifecycle(txid) {
  const cell = $('pendingPhase-' + txid);
  const inputs = (pendingState.inputs.get(txid) || []).slice(0, 10).join(',');
  const params = new URLSearchParams({...(inputs ? {inputs} : {}), ...pendingState.expected.get(txid)}).toString();
  const query = params ? `?${params}` : '';
  try {
    const result = await api(`/api/v1/intel/tx-lifecycle/${encodeURIComponent(pendingState.network)}/${encodeURIComponent(txid)}${query}`);
    if (Array.isArray(result.inputs) && result.inputs.length) pendingState.inputs.set(txid, result.inputs);
    if (cell) cell.innerHTML = pendingPhaseHtml(result) +
      `<br><button class="btn secondary" type="button" data-lifecycle="${escapeHtml(txid)}">Recheck</button>`;
  } catch (err) {
    if (cell) cell.innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>` +
      `<button class="btn secondary" type="button" data-lifecycle="${escapeHtml(txid)}">Retry</button>`;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  $('wPendingLoad').addEventListener('click', loadPending);
  $('wPending').addEventListener('click', event => {
    const button = event.target.closest && event.target.closest('[data-lifecycle]');
    if (button) checkPendingLifecycle(button.getAttribute('data-lifecycle'));
  });
});
