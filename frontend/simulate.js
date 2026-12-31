'use strict';
// Read-only EVM call simulation card on the Explorer utilities page (Phase B A10).
// Nothing is signed or sent: the backend evaluates the call with eth_call / eth_estimateGas / debug_traceCall.

const SIM_ADDRESS = /^0x[0-9a-fA-F]{40}$/;

function simulationCard() {
  return `<div class="card mt" id="simCard"><div class="sectionhead"><div><h2>Simulate a call (read-only)</h2>` +
    `<small>Predict what a call would do against current state. Nothing is signed or sent.</small></div>` +
    `<span class="badge">PREDICTION</span></div><form id="simForm" class="grid" style="grid-template-columns:repeat(2,minmax(0,1fr));gap:9px">` +
    `<select class="field" id="simNet" aria-label="Network"></select>` +
    `<input class="field" id="simValue" placeholder="Value in wei (0x hex, default 0x0)" maxlength="66">` +
    `<input class="field" id="simFrom" placeholder="From address (0x…)" maxlength="42" required>` +
    `<input class="field" id="simTo" placeholder="To / contract address (0x…)" maxlength="42" required>` +
    `<input class="field" id="simData" placeholder="Calldata (0x…, optional)" style="grid-column:1/-1">` +
    `<button class="btn" type="submit" id="simBtn" style="grid-column:1/-1">Simulate</button></form>` +
    `<div id="simOut" class="mt" role="status" aria-live="polite"></div></div>`;
}

function simulationHtml(r) {
  const outcome = r.outcome === 'success' ? '<span class="tag live">Would succeed</span>'
    : `<span class="tag plan">Would revert</span>${r.revert_reason ? ` <b>${escapeHtml(r.revert_reason)}</b>` : ''}`;
  const gas = r.gas_estimate != null ? `Estimated gas ${escapeHtml(r.gas_estimate)}` : `Gas estimate unavailable${r.gas_estimate_error ? `: ${escapeHtml(r.gas_estimate_error)}` : ''}`;
  let trace = `<p class="hint">${escapeHtml(r.trace_note || 'Call tree unavailable.')}</p>`;
  if (r.trace_available && r.trace) {
    const tokens = (r.trace.token_transfers || []).map(t =>
      `<li>${escapeHtml(t.raw_amount)} (raw) of <span class="mono">${escapeHtml(t.contract)}</span>: ` +
      `<span class="mono">${escapeHtml(t.from_address)}</span> → <span class="mono">${escapeHtml(t.to_address)}</span></li>`).join('');
    trace = `<p>${escapeHtml(r.trace.call_count)} call(s) predicted${r.trace.reverted_call_count ? `, ${escapeHtml(r.trace.reverted_call_count)} reverted` : ''}` +
      `${r.trace.truncated ? ' (truncated)' : ''}.</p>` + (tokens ? `<ul>${tokens}</ul>` : '<p class="hint">No token transfers predicted.</p>');
  }
  return `<p>${outcome} · ${gas}</p>${trace}` +
    `<p class="hint">${escapeHtml(r.state || '')} · block ${escapeHtml(r.block || 'latest')} · ${escapeHtml(r.source || '')} · ${escapeHtml(r.retrieved_at || '')}</p>` +
    (r.limitations || []).map(x => `<p class="hint">• ${escapeHtml(x)}</p>`).join('');
}

async function runSimulation(event) {
  if (event) event.preventDefault();
  const body = {from: $('simFrom').value.trim(), to: $('simTo').value.trim(),
    value: $('simValue').value.trim() || '0x0', data: $('simData').value.trim() || '0x'};
  if (!SIM_ADDRESS.test(body.from) || !SIM_ADDRESS.test(body.to)) {
    $('simOut').innerHTML = '<div class="message error">Enter 0x-prefixed 20-byte addresses for From and To.</div>';
    return;
  }
  $('simBtn').disabled = true;
  $('simOut').innerHTML = '<div class="message">Simulating…</div>';
  try {
    const r = await api(`/api/v1/intel/execution/${encodeURIComponent($('simNet').value)}/simulate`,
      {method: 'POST', body: JSON.stringify(body)});
    $('simOut').innerHTML = simulationHtml(r);
  } catch (err) {
    $('simOut').innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>`;
  } finally {
    $('simBtn').disabled = false;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const page = document.querySelector('.page[data-page="utilities"]');
  if (!page || document.getElementById('simCard')) return;
  page.insertAdjacentHTML('beforeend', simulationCard());
  document.addEventListener('amlpro:workspace-ready', () => {
    api('/api/v1/intel/execution/capabilities').then(d => {
      const nets = (d.networks || []).filter(n => n.family === 'EVM').map(n => n.network);
      $('simNet').innerHTML = nets.map(n => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join('');
    }).catch(() => { $('simNet').innerHTML = '<option value="ethereum">ethereum</option>'; });
  });
  $('simForm').addEventListener('submit', runSimulation);
});
