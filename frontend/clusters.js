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

  async function run() {
    if (!W.profile) { notify('Investigate a wallet first', 'error'); return; }
    const net = W.profile.network, addr = W.profile.address, out = $('wClusterOut'), b = $('wCluster');
    const family = (NET_BY[net] || {}).family, url = endpoint(net, addr, family);
    if (!url) { out.innerHTML = '<p class="hint">Related-wallet heuristics are available on UTXO and EVM networks only.</p>'; return; }
    b.disabled = true; out.innerHTML = '<div class="message">Reading source history…</div>';
    try {
      const d = await api(url);
      const count = c => c.shared_input_transaction_count ?? c.shared_deposit_count ?? c.shared_funder_count;
      const rows = d.candidates.map(c => [addrLink(net, c.address), e(c.relationship), e(count(c)), evidenceCell(net, c),
        `<span class="badge b-warn">${e(c.confidence)}</span>`]);
      const cov = d.coverage_status || (d.complete_history ? 'COMPLETE' : 'PARTIAL');
      out.innerHTML = `<p>${d.candidate_count} related wallet lead(s)${d.candidates_truncated ? ` (first ${d.candidates.length} shown)` : ''} · method <b>${e(d.method)}</b> · ` +
        `coverage <span class="badge">${e(cov)}</span></p>` +
        (rows.length ? table(['Wallet', 'Relationship', family === 'UTXO' ? 'Shared transactions' : 'Shared links', 'Evidence', 'Confidence'], rows)
          : '<p class="hint">No related-wallet lead in the retrieved history. This does not mean the wallet has no related wallets.</p>') +
        (d.errors || []).map(x => `<p class="hint">• ${e(x.address || '')} ${e(x.stage || '')}: ${e(x.message || x.error || '')}</p>`).join('') +
        ((d.excluded_service_wallets || []).length ? `<p class="hint">Left out as service wallets (not the account owner): ${(d.excluded_service_wallets || []).map(x => `${e(x.address)} (${e(x.reason)})`).join('; ')}</p>` : '') +
        (d.limitations || []).map(x => `<p class="hint">• ${e(x)}</p>`).join('');
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { b.disabled = false; }
  }

  document.addEventListener('DOMContentLoaded', () => $('wCluster').addEventListener('click', run));
})();
