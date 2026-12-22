'use strict';
(() => {
  const form = document.getElementById('traceForm');
  form.insertAdjacentHTML('afterend', `<div class="formrow mt">
    <button type="button" class="btn secondary" id="forensicRun">Investigate and create case</button>
    <small>Network and seed only. Uses two searches, one wallet page and a bidirectional trace up to 2 hops and 10 expanded wallets. Saves an unverified note.</small>
    </div><pre id="forensicResult" role="status" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>`);
  const button = document.getElementById('forensicRun');
  const output = document.getElementById('forensicResult');

  function report(p, t) {
    const f = p.first_funder;
    const lines = [
      `${p.network} wallet ${p.address} | ${t.generated_at} | ${t.source || 'Source unavailable'}`,
      'One wallet page, both directions, 2 hops, 10 expansions. Paths show connections only. No ownership or onward movement inferred.',
      `Wallet history: ${p.coverage?.history_error ? 'unavailable' : p.coverage?.complete_history ? 'complete' : 'partial or unknown'}`,
      f ? `${f.scope}: ${f.address} | ${f.amount} ${f.asset} | ${f.tx_hash || 'hash unavailable'}` : 'Funder unavailable in sample',
      `Wallet risk: ${p.risk?.band || 'unknown'} | sanctions: ${p.sanctions?.classification || 'unknown'}`,
      `Trace: ${t.data_coverage?.status || 'unknown'} | truncated: ${t.summary?.truncated ?? 'unknown'} | failed histories: ${t.errors?.length ?? 'unknown'}`,
      `Gaps: ${t.completeness?.gap_count ?? 'unknown'}. Missing observations do not establish safety.`
    ];
    function sample(label, rows, limit, format) {
      lines.push(`${label} (${Math.min(limit, rows.length)} of ${rows.length} observed)`);
      lines.push(...rows.slice(0, limit).map(format));
    }
    sample('Coverage gaps', t.completeness?.gaps || [], 4, g => g.title);
    sample('Risk paths', t.exposures || [], 4, x => `${x.exposure} | ${x.path.join(' -> ')}`);
    sample('Possible bridge hops (destination chain unverified)',
      (t.dead_ends?.endpoints || []).filter(x => x.reason === 'bridge'), 4, x => `Hop ${x.hop} | ${x.address}`);
    const evidence = e => `${e.amount} ${e.asset} | ${e.tx_hash || 'hash unavailable'} | ${e.source || 'source unavailable'}`;
    for (const [direction, label] of [['in', 'Sources'], ['out', 'Uses']]) {
      sample(label, (p.transfers || []).filter(e => e.direction === direction), 5,
        e => `${direction === 'in' ? e.from_address : e.to_address} | ${evidence(e)}`);
    }
    sample('Trace edges', t.edges, 12, e => `Hop ${e.hop} | ${e.from} -> ${e.to} | ${evidence(e)}`);
    const text = lines.join('\n');
    return text.length > 20000 ? text.slice(0, 19950) + '\n[Note truncated at case size limit]' : text;
  }

  button.addEventListener('click', async () => {
    const network = document.getElementById('trNetwork').value;
    const seed = document.getElementById('trSeed').value.trim();
    if (button.disabled) return;
    if (!network || !seed) {
      output.textContent = 'Select a network and enter a seed wallet.';
      return;
    }
    button.disabled = true;
    output.textContent = 'Investigating…';
    let note;
    try {
      const p = await api(`/api/v1/intel/wallet/${encodeURIComponent(network)}/${encodeURIComponent(seed)}?pages=1&trace_hops=0`);
      const t = await api('/api/v1/intel/trace', {method: 'POST', body: JSON.stringify({
        network, seed: p.address, direction: 'both', max_hops: 2, max_addresses: 10
      })});
      if (p.network !== network || t.network !== network || t.seed !== p.address) throw new Error('Inconsistent investigation subject');
      note = report(p, t);
      const saved = await api('/api/v1/case-intake/case', {method: 'POST', body: JSON.stringify({
        title: `Investigation of ${network} ${p.address}`.slice(0, 180), text: note,
        selections: [{kind: 'wallet', network, reference: p.address}]
      })});
      output.textContent = `Saved to case ${saved.case.id}\n${note}`;
    } catch (err) {
      output.textContent = (note ? 'Save unconfirmed. Check Cases before retrying.\n' + note : 'Investigation stopped before saving.') + '\n' + err.message;
    } finally {
      button.disabled = false;
    }
  });
})();
