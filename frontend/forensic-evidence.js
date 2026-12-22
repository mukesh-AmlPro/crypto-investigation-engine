'use strict';
(() => {
  // Signed evidence report. Every value comes from a provider or an investigator label, so everything is escaped.
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const PATH_STATUS = {
    AMOUNT_BOUND: '', ASSET_CHANGED: 'The asset changes along this path, so no amount is given.',
    TIME_ORDER_CONTRADICTED: 'The transfer times do not allow this order. Shown for review, with no amount.'
  };

  function amountsText(rows) {
    return rows.length ? rows.map(a => `at most ${esc(a.at_most)} ${esc(a.asset)}` +
      (a.at_most_pct ? ` (${esc(a.at_most_pct)}% of sampled total)` : '')).join('<br>') : 'No amount can be stated';
  }

  function sideHtml(title, rows) {
    if (!rows.length) return `<h3>${title}</h3><p class="hint">No flagged address found in the retrieved records.</p>`;
    return `<h3>${title}</h3>` + rows.map(r => `<details><summary><span class="mono">${esc(r.address)}</span> · ${esc(r.exposure)} · ${amountsText(r.amounts)}</summary>` +
      `<p>${esc(r.sanctions)}${r.labels.length ? ' · ' + r.labels.map(esc).join(', ') : ''}</p>` +
      r.paths.map((p, i) => `<h4>Path ${i + 1} · ${esc(p.hops)} hop(s)</h4>` + (PATH_STATUS[p.status] ? `<p class="hint">${PATH_STATUS[p.status]}</p>` : '') +
        (p.time_order_unverified ? '<p class="hint">Some transfers have no time, so their order is unverified.</p>' : '') +
        '<ol>' + p.legs.map(l => `<li><span class="mono">${esc(l.from)} → ${esc(l.to)}</span><ul>` +
          l.transfers.map(t => `<li>${esc(t.amount)} ${esc(t.asset)} · ${esc(t.timestamp || 'time unavailable')} · <span class="mono">${esc(t.tx_hash)}</span></li>`).join('') +
          (l.transfer_count > l.transfers.length ? `<li>${esc(l.transfer_count - l.transfers.length)} more not listed</li>` : '') + '</ul></li>').join('') + '</ol>').join('') +
      '</details>').join('');
  }

  function loopsHtml(f) {
    if (!f) return '';
    return '<h3>Circular flows</h3>' + (f.loops.length ? f.loops.map(l => `<details><summary>${esc(l.hops - 1)} other wallet(s) · ${amountsText(l.amounts).replace(/sampled total/g, 'amount sent')}${l.through_service.length ? ' · through a labelled service' : ''}</summary>` +
      `<p class="mono">${l.path.map(esc).join(' → ')}</p>` + (l.time_order_unverified ? '<p class="hint">Some transfers have no time, so their order is unverified.</p>' : '') +
      '<ol>' + l.legs.map(g => `<li>${g.transfers.map(t => `${esc(t.amount)} ${esc(t.asset)} · ${esc(t.timestamp || 'time unavailable')} · <span class="mono">${esc(t.tx_hash)}</span>`).join('<br>')}</li>`).join('') + '</ol></details>').join('')
      : '<p class="hint">No loop back to this wallet was found in the retrieved records.</p>') +
      (f.found > f.loops.length ? `<p class="hint">${esc(f.found - f.loops.length)} more loop(s) not listed.</p>` : '') +
      (f.search_truncated ? '<p class="hint">Search limit reached. More loops may exist.</p>' : '') + `<p class="hint">${esc(f.note)}</p>`;
  }

  function deviationHtml(d) {
    if (!d) return '';
    const heading = '<h3>Behaviour deviation</h3>';
    if (d.status !== 'COMPARED') return heading +
      `<p>Two separate periods with at least ${esc(d.minimum_per_window)} dated transfers with known assets each are needed.</p>`;
    return heading + `<p><b>${esc(d.score)} of 100</b> · counterparties ${esc(d.components.counterparties)}, assets ${esc(d.components.asset_mix)}, direction ${esc(d.components.direction)}</p>` +
      `<p class="hint">${esc(d.earlier)} earlier transfers compared with ${esc(d.later)} from ${esc(d.later_starts_at)}. ${esc(d.note)}</p>`;
  }

  function evidenceHtml(r) {
    const x = r.inverse_exposure, b = r.behaviour_similarity, k = r.block_anchors, c = r.coverage;
    const s = r.seed_screening;
    return `<h2>Forensic evidence report</h2><p class="${s?.flagged ? 'message error' : ''}"><b>${esc(r.conclusion)}</b></p>` +
      (s ? `<p>This wallet: ${esc(s.sanctions)}${s.labels.length ? ' · ' + s.labels.map(l => `${esc(l.label)} (${esc(l.classification)}, ${esc(l.source)})`).join('; ') : ' · no label on record'}</p>` : '') +
      `<p class="hint">Coverage ${esc(c.status || 'unknown')}${c.truncated ? ', trace limit reached' : ''} · ${esc(c.transfers_used)} of ${esc(c.transfers_retrieved)} transfers used · ${esc(c.failed_histories)} failed histories</p>` +
      sideHtml('Where flagged funds may have come from', x.source_of_funds) + sideHtml('Flagged addresses reached', x.use_of_funds) +
      (x.paths_truncated ? '<p class="hint">Path limit reached. More paths may exist.</p>' : '') + `<p class="hint">${esc(x.note)}</p>` +
      loopsHtml(r.circular_flows) + deviationHtml(r.behaviour_deviation) +
      '<h3>Movement narrative</h3>' + (r.narrative.length ? '<ol>' + r.narrative.map(s => `<li>${esc(s.text)}${s.unlisted_token ? ' <span class="hint">(token contract is not on the issuer list)</span>' : ''}<br><span class="hint mono">${esc(s.tx_hash)}</span></li>`).join('') + '</ol>' : '<p class="hint">No settled transfer with a transaction hash was retrieved.</p>') +
      '<h3>Similar behaviour</h3>' + (b.status === 'COMPARED' ? '<ul>' + b.wallets.map(w => `<li><span class="mono">${esc(w.address)}</span> · ${esc(w.score)} of 100 · shared counterparties ${esc(w.components.shared_counterparties)}, active hours ${esc(w.components.active_hours)}, first funder ${esc(w.components.common_first_funder)}, assets ${esc(w.components.asset_mix)}</li>`).join('') + '</ul>' : `<p class="hint">Not enough transfers to compare. At least ${esc(b.minimum_transfers)} per wallet are needed.</p>`) + `<p class="hint">${esc(b.note)}</p>` +
      '<h3>Block anchors</h3>' + (k.anchors.length ? '<ul>' + k.anchors.map(a => `<li>Block ${esc(a.height)} · ${esc(a.timestamp)} · <span class="mono">${esc(a.block_hash)}</span>${a.time_matches_transfer === false ? ' · <b>block time differs from the transfer record</b>' : ''}</li>`).join('') + '</ul>' : `<p class="hint">${k.blocks_cited ? 'No block hash could be read.' : 'No transaction with a block number was cited.'}</p>`) +
      (k.transactions_without_block ? `<p class="hint">${esc(k.transactions_without_block)} cited transaction(s) have no block number from this source.</p>` : '') +
      (k.failed.length || k.blocks_not_read ? `<p class="hint">${esc(k.failed.length)} block(s) failed, ${esc(k.blocks_not_read)} not read.</p>` : '') + `<p class="hint">${esc(k.note)}</p>` +
      `<h3>Integrity</h3><p class="mono">SHA-256 ${esc(r.content_sha256)}</p><p class="hint">${r.signature?.status === 'signed' ? 'Signed with key ' + esc(r.signature.key_id) + '. Check it at <a href="/verify-report">Verify a report</a>.' : esc(r.signature?.note || 'Unsigned')}</p>` +
      r.limitations.map(l => `<p class="hint">• ${esc(l)}</p>`).join('');
  }

  document.getElementById('forensicResult').insertAdjacentHTML('afterend', `<div class="formrow mt"><button type="button" class="btn secondary" id="evidenceRun">Forensic evidence report</button>
    <button type="button" class="btn secondary hidden" id="evidenceSave">Download JSON</button>
    <small>Pro plan. Uses one search. Traces both directions, 2 hops and up to 10 wallets, then signs the result.</small></div>
    <div id="evidenceStatus" role="status"></div><div id="evidenceReport" style="overflow-wrap:anywhere"></div>`);
  const run = document.getElementById('evidenceRun'), save = document.getElementById('evidenceSave');
  const state = document.getElementById('evidenceStatus'), view = document.getElementById('evidenceReport');
  let current = null;
  run.addEventListener('click', async () => {
    const network = document.getElementById('trNetwork').value, seed = document.getElementById('trSeed').value.trim();
    if (run.disabled) return;
    if (!network || !seed) { state.textContent = 'Select a network and enter a seed wallet.'; return; }
    run.disabled = true; current = null; view.innerHTML = ''; save.classList.add('hidden');
    state.textContent = 'Building the report. This can take about a minute.';
    try {
      const r = await api('/api/v1/intel/forensic-report', {method: 'POST', body: JSON.stringify({network, seed})});
      view.innerHTML = evidenceHtml(r); current = r; state.textContent = 'Report ready.'; save.classList.remove('hidden');
    } catch (err) { state.textContent = err.message; } finally { run.disabled = false; }
  });
  save.addEventListener('click', () => {
    if (current) download(`amlpro-forensic-${current.report_id}.json`, JSON.stringify(current, null, 2), 'application/json');
  });
  globalThis.forensicEvidence = {evidenceHtml};
})();
