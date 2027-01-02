// AMLPro: are saved transactions still in the block in which they were read? (S2.10, S3.21)
// A block can only be replaced while it is young, so only transfers that were read within three hours of their time are asked for.
'use strict';
(function (root) {
  const YOUNG = 3 * 3600 * 1000, MAX = 60;
  const WORD = {SAME: 'still in its block', MOVED: 'in another block now', WAITING: 'in no block, it waits again', GONE: 'no longer on the chain', FOUND: 'on the chain', UNKNOWN: 'could not be checked'};
  const CHANGED = new Set(['MOVED', 'WAITING', 'GONE']);

  function young(t) {
    const made = Date.parse(t.timestamp || ''), read = Date.parse(t.retrieved_at || '');
    return Boolean(t.tx_hash) && Number.isSafeInteger(t.block) && Number.isFinite(made) && Number.isFinite(read) && read - made < YOUNG;
  }
  // rows: transfers with net or network. Each transaction is asked once. Returns {results, asked, left}; nothing is asked when nothing was young.
  async function check(rows, network, all = false) {
    const wanted = new Map();
    for (const t of rows) if (all ? t.tx_hash : young(t)) { const net = t.net || t.network || network, key = net + '|' + t.tx_hash;
      if (!wanted.has(key)) wanted.set(key, {network: net, tx_hash: t.tx_hash, ...(Number.isSafeInteger(t.block) ? {block: t.block} : {}), ...(/^(0x)?[0-9a-f]{64}$/i.test(t.block_hash || '') ? {block_hash: t.block_hash} : {})}); }
    const items = [...wanted.values()].slice(0, MAX), left = wanted.size - items.length;
    if (!items.length) return {results: new Map(), asked: 0, left: 0, changed: 0};
    const d = await api('/api/v1/intel/chain-check', {method: 'POST', body: JSON.stringify({items})});
    return {results: new Map(d.results.map(r => [r.network + '|' + r.tx_hash, r])), asked: items.length, left, changed: d.changed, note: d.note, checked_at: d.checked_at};
  }
  // Mark the rows of a saved canvas or trace. The result is written on the row, so the evidence panel and the edge show it.
  async function mark(rows, network) {
    const found = await check(rows, network);
    for (const t of rows) { const r = found.results.get((t.net || t.network || network) + '|' + t.tx_hash); if (r && CHANGED.has(r.state)) t.chain_check = {state: r.state, block: r.block, detail: r.detail, checked_at: found.checked_at}; }
    if (found.changed) notify(`${found.changed} saved transaction(s) are not where they were read: the network replaced their block. They are marked, and paths over them are no longer supported.`, 'error');
    return found;
  }
  const say = c => c ? 'transaction ' + (WORD[c.state] || WORD.UNKNOWN) + (c.state === 'MOVED' && c.block != null ? ' (block ' + c.block + ')' : '') : '';
  root.chainCheck = {check, mark, say, young, WORD, CHANGED};
})(globalThis);
