'use strict';
// S4.10.01: replaced, cancelled or sped up? Used by the Transaction page and the pending card.

const TXR_WARN = {CANCELLED: 1, DIFFERENT: 1, REPLACED: 1, NONCE_TAKEN: 1};

function txReplacementHtml(r) {
  const c = r.comparison || r, e = v => escapeHtml(v ?? '—');
  const p = (items, cls) => (items || []).map(x => `<p class="${cls}">${escapeHtml(x)}</p>`).join('');
  const code = c.outcome || r.phase;
  let html = p(c.warnings, 'notice') + `<p><span class="tag ${TXR_WARN[code] ? 'plan' : 'live'}" data-outcome="${e(code)}">${e(c.label || ({NOT_FOUND: 'Not found', UNCONFIRMED: 'Waiting: not confirmed yet', CONFIRMED: 'Confirmed: not replaced', REPLACED: 'Replaced', UNAVAILABLE: 'Provider unavailable: nothing is claimed'})[r.phase] || 'Unknown')}</span></p>`;
  const repl = r.mined ? r.mined.tx_hash : r.replacement && r.replacement.txid;
  if (repl) html += `<p>${r.mined ? 'Mined instead' : 'Replacing transaction'}: <span class="mono" style="overflow-wrap:anywhere">${e(repl)}</span></p>`;
  if (r.mined) html += `<p>To <span class="mono" style="overflow-wrap:anywhere">${e(r.mined.to || 'new contract')}</span> · ${e(r.mined.amount)} ${e(r.mined.asset)} · data: ${e(r.mined.data_label)}` +
    (r.mined.token_to ? ` · token paid to <span class="mono" style="overflow-wrap:anywhere">${e(r.mined.token_to)}</span>` : '') + '</p>';
  if (r.basis) html += `<p class="hint">Based on ${e(r.basis)}. Sender ${e(r.sender)}, nonce ${e(r.nonce)}.</p>`;
  const diffs = c.differences || [];
  const list = (title, rows) => `<p><b>${title}</b></p><ul style="padding-left:18px;overflow-wrap:anywhere">${rows.map(row => `<li>${row}</li>`).join('')}</ul>`;
  if (diffs.length) html += r.mined
    ? list('What differs', diffs.map(d => `${e(d.field)}<br>first: ${e(d.original)}<br>mined: ${e(d.mined)}`))
    : list('Outputs that changed', diffs.map(d => `${e(d.address)}<br>first: ${e(d.original ?? 'not paid')}<br>replacement: ${e(d.replacement ?? 'not paid')}`));
  else if (c.outputs && c.outputs.length) html += list('Replacement pays', c.outputs.map(o => `${e(o.address)}: ${e(o.amount)}`));
  if (r.comparison) html += p(c.notes, 'hint');
  else html += p(r.notes, 'hint') + (r.note ? p([r.note], 'hint') : '') + (r.reason ? p([r.reason], 'hint') : '');
  if (r.history_note) html += '<p class="hint"><b>History.</b> ' + e(r.history_note) + '</p>' +
    (r.history || []).map(h => `<p class="hint">${e(h.at)} · ${e(h.what)}</p>`).join('');
  return html;
}

function txReplaceClear() { $('txReplace').innerHTML = ''; $('txReplace').classList.add('hidden'); }

function txReplaceOffer(network, hash, missing) {
  const evm = NET_BY[network]?.family === 'EVM';
  if (!evm && network !== 'bitcoin' && network !== 'litecoin') return;
  const field = (id, label, extra = '') => `<label class="hint" style="flex:1 1 220px;min-width:0">${label}<input class="field address" id="${id}" style="width:100%;min-width:0" autocomplete="off" ${extra}></label>`;
  $('txReplace').innerHTML = '<h2>Replaced, cancelled or dropped?</h2>' +
    (missing ? '<p>This hash was not found. It may have been replaced, cancelled, dropped, never broadcast, or belong to another network. That is not proof that it never existed.</p>'
      : '<p>This transaction is not confirmed. It can still be replaced or dropped.</p>') +
    '<form id="txrForm" class="formrow" style="flex-wrap:wrap;align-items:end">' +
    (evm ? field('txrSender', 'Sender address', 'maxlength="42"') + field('txrNonce', 'Nonce', 'inputmode="numeric" maxlength="12"')
      : field('txrInputs', 'Inputs it spent (txid:number, comma separated)', 'maxlength="800"')) +
    field('txrTo', 'Who should have been paid (optional)', 'maxlength="130"') +
    (evm ? '' : field('txrAmount', 'Amount expected (optional)', 'maxlength="40" inputmode="decimal"')) +
    '<button class="btn secondary" type="submit" id="txrBtn">Check for a replacement</button></form>' +
    '<div id="txrOut" aria-live="polite"></div>';
  $('txReplace').classList.remove('hidden');
  $('txrForm').addEventListener('submit', async event => {
    event.preventDefault();
    const q = new URLSearchParams();
    for (const [key, id] of [['sender', 'txrSender'], ['nonce', 'txrNonce'], ['inputs', 'txrInputs'], ['expect_to', 'txrTo'], ['expect_amount', 'txrAmount']]) {
      const value = $(id)?.value?.trim();
      if (value) q.set(key, value);
    }
    if (q.has('nonce') && !/^\d+$/.test(q.get('nonce'))) { $('txrOut').textContent = 'The nonce is a whole number.'; return; }
    $('txrBtn').disabled = true; $('txrOut').textContent = 'Checking…';
    try {
      const r = await api(`/api/v1/intel/tx-replacement/${encodeURIComponent(network)}/${encodeURIComponent(hash)}?${q}`);
      $('txrOut').innerHTML = txReplacementHtml(r);
    } catch (err) {
      $('txrOut').textContent = 'Check unavailable. ' + err.message;
    } finally { $('txrBtn').disabled = false; }
  });
}
