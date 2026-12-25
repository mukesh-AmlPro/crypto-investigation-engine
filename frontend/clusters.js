// AMLPro: related-wallet heuristics card on the Wallet intelligence page.
// UTXO networks: co-spent inputs. EVM networks: wallets funded by the same externally owned account.
// Both are weak HEURISTIC leads with evidence, never a claim of common ownership.
'use strict';
(function () {
  const e = s => escapeHtml(s);

  function endpoint(net, addr, family) {
    const a = encodeURIComponent(addr), n = encodeURIComponent(net);
    if (family === 'UTXO') return `/api/v1/intel/clusters/${n}/${a}?hops=1&max_addresses=10`;
    if (family === 'EVM') return `/api/v1/intel/clusters/${n}/${a}/account-model`;
    return null;
  }

  function evidenceCell(net, c) {
    return (c.evidence || []).slice(0, 3).map(ev => ev.deposit_address
      ? `both paid ${addrLink(net, ev.deposit_address)} (sweeps to ${e(ev.exchange_label)}): ${ev.seed_deposit_tx_hash ? txLink(net, ev.seed_deposit_tx_hash) : '—'} · ${txLink(net, ev.peer_deposit_tx_hash)}`
      : ev.funder
      ? `funder ${addrLink(net, ev.funder)}: ${txLink(net, ev.seed_funding_tx_hash)} → ${txLink(net, ev.peer_funding_tx_hash)}`
      : txLink(net, ev.tx_hash)).join('<br>') + (c.evidence_truncated || (c.evidence || []).length > 3 ? '<br><span class="hint">more evidence not shown</span>' : '');
  }

  const WHY = {possible_coinjoin: 'several inputs and equal outputs, possibly a CoinJoin', incomplete_transaction: 'not all inputs or outputs are known', excluded_by_a_person: 'left out by a person'};
  const why = r => e(WHY[r] || r);
  const list = xs => xs.length ? '<ul>' + xs.map(x => `<li style="overflow-wrap:anywhere">${x}</li>`).join('') + '</ul>' : '';

  // Bitcoin only: the rules, what speaks against the group, and corrections by a person as versions.
  function profileHtml(net, d) {
    const p = d.entity_profile;
    if (!p) return '';
    const old = p.latest_version != null && p.correction_version !== p.latest_version, txs = [...new Set(d.candidates.flatMap(c => (c.evidence || []).map(x => x.tx_hash)))].slice(0, 20);
    const against = [...p.not_joined.map(x => `${addrLink(net, x.address)} was not joined: ${x.evidence.map(v => `${txLink(net, v.tx_hash)} (${why(v.reason)})`).join(', ')}`),
      ...d.candidates.filter(c => (c.evidence_against || []).length).map(c => `${addrLink(net, c.address)} is in the group, but also met in: ${c.evidence_against.map(v => `${txLink(net, v.tx_hash)} (${why(v.reason)})`).join(', ')}`),
      ...(p.label_warnings || []).map(e)];
    return `<h3>Group version ${e(p.correction_version)}${old ? ` of ${e(p.latest_version)} (an older version)` : ''}</h3><p class="hint">A group is an inference from the rules below. It does not say who owns the addresses.</p>` +
      `<h4>What speaks against joining</h4>${list(against) || '<p class="hint">Nothing in the transactions that were read.</p>'}` +
      `<h4>Change</h4>${list([...p.possible_change.map(c => `${addrLink(net, c.address)} got change in ${txLink(net, c.tx_hash)}`), ...(p.same_form_outputs || []).map(c => `${addrLink(net, c.address)} may be change in ${txLink(net, c.tx_hash)} (very weak: same address form only; not joined)`)]) || '<p class="hint">None marked.</p>'}` +
      `<h4>Corrections</h4>${list(p.corrections.map(c => `Version ${e(c.version)}: ${txLink(net, c.tx_hash)} ${c.action === 'exclude' ? 'left out' : 'put back'} by ${e(c.created_by || 'unknown')}, ${e(fmtTime(c.created_at))}. ${e(c.reason)}`)) || '<p class="hint">None in this version.</p>'}` +
      (p.latest_version ? `<div class="formrow">${Array.from({length: Math.min(p.latest_version + 1, 21)}, (_, i) => p.latest_version - i).map(v => `<button type="button" class="btn secondary" data-cluster-version="${v}"${v === p.correction_version ? ' disabled' : ''}>Version ${v}</button>`).join('')}</div>` : '') +
      (old ? '' : `<form id="wClusterFix" class="formrow"><select class="field" name="tx" aria-label="Transaction">${txs.map(t => `<option value="exclude:${e(t)}">Leave out ${e(short(t))}</option>`).join('')}${(p.excluded_transactions || []).map(t => `<option value="restore:${e(t)}">Put back ${e(short(t))}</option>`).join('')}</select>` +
        `<input class="field" name="reason" aria-label="Reason" placeholder="Reason (kept with the correction)" minlength="5" maxlength="500" required style="flex:1 1 240px;min-width:0"><button class="btn secondary" type="submit"${txs.length + (p.excluded_transactions || []).length ? '' : ' disabled'}>Save correction</button></form><div id="wClusterFixOut" role="status" aria-live="polite"></div>`) +
      `<h4>Rules</h4>${list(Object.values(p.rules || {}).map(e))}`;
  }

  async function correct(form) {
    const [action, tx] = form.elements.tx.value.split(':'), say = $('wClusterFixOut');
    try {
      await api(`/api/v1/intel/clusters/${encodeURIComponent(shown.network)}/${encodeURIComponent(shown.address)}/corrections`, {method: 'POST', body: JSON.stringify({action, tx_hash: tx, reason: form.elements.reason.value, after_version: shown.entity_profile.latest_version})});
      await run();
    } catch (err) { say.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }
  let shown = null;

  async function run(version) {
    if (!W.profile) { notify('Investigate a wallet first', 'error'); return; }
    const net = W.profile.network, addr = W.profile.address, asked = Number.isInteger(version) ? '&version=' + version : '', out = $('wClusterOut'), b = $('wCluster');
    const family = (NET_BY[net] || {}).family, url = endpoint(net, addr, family);
    if (!url) { out.innerHTML = '<p class="hint">Related-wallet heuristics are available on UTXO and EVM networks only.</p>'; return; }
    b.disabled = true; out.innerHTML = '<div class="message">Reading source history…</div>';
    try {
      const d = await api(url + (family === 'UTXO' ? asked : ''));
      if (!W.profile || W.profile.address !== addr || W.profile.network !== net) return;  // another wallet was opened meanwhile
      shown = d;
      const count = c => c.shared_input_transaction_count ?? c.shared_deposit_count ?? c.shared_funder_count;
      const rows = d.candidates.map(c => [addrLink(net, c.address), e(c.relationship), e(count(c)), evidenceCell(net, c),
        `<span class="badge b-warn">${e(c.confidence)}</span>`]);
      const cov = d.coverage_status || (d.complete_history ? 'COMPLETE' : 'PARTIAL');
      out.innerHTML = `<p>${d.candidate_count} related wallet lead(s)${d.candidates_truncated ? ` (first ${d.candidates.length} shown)` : ''} · method <b>${e(d.method)}</b> · ` +
        `coverage <span class="badge">${e(cov)}</span></p>` +
        (rows.length ? table(['Wallet', 'Relationship', family === 'UTXO' ? 'Shared transactions' : 'Shared links', 'Evidence', 'Confidence'], rows)
          : '<p class="hint">No related-wallet lead in the retrieved history. This does not mean the wallet has no related wallets.</p>') +
        (d.errors || []).map(x => `<p class="hint">• ${e(x.address || '')} ${e(x.stage || '')}: ${e(x.message || x.error || '')}</p>`).join('') + profileHtml(net, d) +
        ((d.excluded_service_wallets || []).length ? `<p class="hint">Left out as service wallets (not the account owner): ${(d.excluded_service_wallets || []).map(x => `${e(x.address)} (${e(x.reason)})`).join('; ')}</p>` : '') +
        (d.limitations || []).map(x => `<p class="hint">• ${e(x)}</p>`).join('');
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { b.disabled = false; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('wCluster').addEventListener('click', () => run());
    $('wClusterOut').addEventListener('click', event => { const b = event.target.closest('[data-cluster-version]'); if (b) run(Number(b.dataset.clusterVersion)); });
    $('wClusterOut').addEventListener('submit', event => { if (event.target.id === 'wClusterFix') { event.preventDefault(); correct(event.target); } });
  });
  globalThis.clusterUi = {profileHtml};
})();
