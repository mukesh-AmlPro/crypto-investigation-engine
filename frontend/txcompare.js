// AMLPro S3.19.05: two transactions side by side, and what they have in common. Works on the two loaded records; nothing is inferred.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const list = v => Array.isArray(v) ? v : [];
  const isEvm = n => NET_BY[n]?.family === 'EVM';
  const key = (net, a) => isEvm(net) ? String(a).toLowerCase() : String(a);

  // Exact decimal text arithmetic: amounts have up to 18 places and must not become floats.
  function units(text, places) {
    const m = /^(-?)(\d+)(?:\.(\d+))?$/.exec(String(text ?? '')); if (!m) return null;
    return BigInt(m[1] + m[2] + (m[3] || '').padEnd(places, '0').slice(0, places));
  }
  const places = t => (/\.(\d+)$/.exec(String(t ?? '')) || ['', ''])[1].length;
  function decimal(value, p) {
    const negative = value < 0n, digits = (negative ? -value : value).toString().padStart(p + 1, '0');
    const text = p ? digits.slice(0, -p) + '.' + digits.slice(-p) : digits;
    return (negative ? '-' : '') + (p ? text.replace(/\.?0+$/, '') : text);
  }
  const FAILED = /^(failed|error|reverted)$/i;

  function totals(t) {
    const out = new Map();
    if (FAILED.test(t.status || '')) return out;
    for (const x of list(t.transfers)) {
      if (FAILED.test(x.status || '')) continue;
      const id = (x.contract ? key(t.network, x.contract) : 'native') + '|' + (x.asset || '?');
      const row = out.get(id) || {asset: x.asset || '?', contract: x.contract || null, amounts: [], count: 0};
      row.count++; row.amounts.push(x.amount); out.set(id, row);
    }
    for (const row of out.values()) {
      const p = Math.max(...row.amounts.map(places), 0), parts = row.amounts.map(a => units(a, p));
      row.total = parts.includes(null) ? null : decimal(parts.reduce((a, b) => a + b, 0n), p);
    }
    return out;
  }

  function roles(t) {
    const out = new Map(), add = (a, r) => { if (!a) return; const k = key(t.network, a); if (!out.has(k)) out.set(k, {address: a, roles: new Set()}); out.get(k).roles.add(r); };
    add(t.from, 'sender of the transaction'); add(t.to, 'called or paid address');
    for (const x of list(t.transfers)) { add(x.from_address, 'paid from'); add(x.to_address, 'paid to'); if (x.contract) add(x.contract, 'token contract'); }
    return out;
  }

  globalThis.txCompare = function (a, b) {
    const ra = roles(a), rb = roles(b), comparable = a.network === b.network || (isEvm(a.network) && isEvm(b.network));
    const shared = comparable ? [...ra].filter(([k]) => rb.has(k)).map(([k, v]) => ({address: v.address, first: [...v.roles], second: [...rb.get(k).roles],
      labels: list(list(a.parties).find(p => key(a.network, p.address) === k)?.labels).map(l => l.label)})) : [];
    const ta = totals(a), tb = totals(b), assets = [];
    for (const [k, x] of ta) {
      const y = a.network === b.network ? tb.get(k) : null;
      if (!y) continue;
      const p = Math.max(places(x.total), places(y.total)), u = units(x.total, p), v = units(y.total, p);
      assets.push({asset: x.asset, contract: x.contract, first: x.total, second: y.total, difference: u == null || v == null ? null : decimal(v - u, p)});
    }
    const seconds = a.timestamp && b.timestamp ? Math.round((Date.parse(b.timestamp) - Date.parse(a.timestamp)) / 1000) : NaN;
    return {same: a.network === b.network && key(a.network, a.tx_hash) === key(b.network, b.tx_hash), comparable, shared, assets, seconds: Number.isFinite(seconds) ? seconds : null,
      same_block: a.network === b.network && a.block != null && String(a.block) === String(b.block), totals: [[...ta.values()], [...tb.values()]]};
  };

  function gap(s) {
    const n = Math.abs(s), text = n >= 172800 ? Math.round(n / 86400) + ' days' : n >= 7200 ? (n / 3600).toFixed(1) + ' hours' : n >= 120 ? Math.round(n / 60) + ' minutes' : n + ' seconds';
    return n === 0 ? 'at the same time' : text + (s > 0 ? ' later' : ' earlier');
  }

  function column(t, name, sums) {
    const row = (label, html) => `<div class="mt" style="overflow-wrap:anywhere"><span class="hint">${label}</span><br>${html}</div>`;
    return `<div class="card"><h3 style="font-size:15px">${name}: ${e(netName(t.network))}</h3>${row('Transaction', txLink(t.network, t.tx_hash))}` +
      row('Status, block, time', `${e(t.status || 'unknown')}, ${e(t.block ?? 'none')}, ${t.timestamp ? e(fmtTime(t.timestamp)) : 'time unknown'}`) +
      row('From', t.from ? addrLink(t.network, t.from, t.from) : 'several or unknown') + row('To', t.to ? addrLink(t.network, t.to, t.to) : 'several or none') +
      row('Fee', `${e(t.fee ?? 'unknown')} ${e(t.fee_asset || '')}`) + row('Risk', e(t.risk?.headline || t.risk?.band || 'not assessed')) +
      row(`Moved (${list(t.transfers).length} transfer${list(t.transfers).length === 1 ? '' : 's'})`, sums.slice(0, 10).map(x => `${e(x.total ?? 'unknown')} ${e(x.asset)}${x.count > 1 ? ` <span class="hint">in ${x.count} transfers</span>` : ''}`).join('<br>') +
        (sums.length > 10 ? `<br><span class="hint">and ${sums.length - 10} more assets</span>` : '') || 'nothing') + '</div>';
  }

  globalThis.txCompareHtml = function (a, b) {
    const c = globalThis.txCompare(a, b);
    if (c.same) return '<p>This is the same transaction. Enter another one.</p>';
    return `<div class="two mt">${column(a, 'First', c.totals[0])}${column(b, 'Second', c.totals[1])}</div><h3 style="font-size:15px" class="mt">What they have in common</h3><ul>` +
      `<li>${c.seconds == null ? 'The time between them is unknown.' : 'The second was ' + e(gap(c.seconds)) + (c.seconds ? ' than the first' : '') + (c.same_block ? ', in the same block' : '') + '.'}</li>` +
      `<li>${!c.comparable ? 'Addresses on these two networks have different forms, so they were not compared.' : c.shared.length ? `${c.shared.length} address${c.shared.length === 1 ? '' : 'es'} in both.` : 'No address in both.'}` +
      `${c.comparable && a.network !== b.network && c.shared.length ? ' On different networks the same address is the same key for a normal wallet, but a contract can belong to someone else.' : ''}</li></ul>` +
      (c.shared.length ? '<div class="tablewrap">' + table(['Address', 'In the first', 'In the second', 'Labels'], c.shared.slice(0, 50).map(s => [addrLink(a.network, s.address, s.address), e(s.first.join(', ')), e(s.second.join(', ')), e(s.labels.join(', ') || '—')])) + '</div>' : '') +
      (c.shared.length > 50 ? '<p class="hint">Only the first 50 are shown.</p>' : '') +
      (c.assets.length ? '<div class="tablewrap mt">' + table(['Same asset', 'First', 'Second', 'Difference'], c.assets.map(x => [e(x.asset) + (x.contract ? `<br><span class="hint mono">${e(short(x.contract))}</span>` : ''), e(x.first ?? 'unknown'), e(x.second ?? 'unknown'), e(x.difference ?? 'unknown')])) + '</div>' : '') +
      '<p class="hint">Totals add every transfer in the transaction, so money that passes through several addresses counts each time. Shared services such as exchanges, routers and token contracts appear in unrelated transactions. Nothing here shows that the same person made both.</p>';
  };

  document.addEventListener('DOMContentLoaded', () => {
    const after = $('txAssistant');
    if (!after) return;
    after.insertAdjacentHTML('afterend', '<div class="card mt" id="txCompareCard"><div class="sectionhead"><div><h2>Compare with another transaction</h2><small>Side by side, with the addresses, assets and time they share. Uses one transaction search.</small></div></div>' +
      '<form id="txcForm" class="formrow"><select class="field" id="txcNet" aria-label="Network of the other transaction"></select><input class="field address" id="txcHash" maxlength="160" autocomplete="off" required placeholder="Transaction hash" ' +
      'aria-label="Other transaction hash" style="flex:1 1 280px;min-width:0"><button class="btn secondary" type="submit" id="txcBtn">Compare</button></form><div id="txcOut" aria-live="polite"></div></div>');
    let shown = null;
    const fill = () => { if (!$('txcNet').options.length && $('txNetwork').options.length) $('txcNet').innerHTML = $('txNetwork').innerHTML; if (TX && !$('txcHash').value) $('txcNet').value = TX.network; };
    $('txcForm').addEventListener('focusin', fill);
    new MutationObserver(() => { fill(); if (shown && shown !== TX) { shown = null; $('txcOut').innerHTML = ''; } }).observe($('txId'), {childList: true, characterData: true, subtree: true});
    $('txcForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const first = TX, button = $('txcBtn'), out = $('txcOut');
      if (!first || button.disabled) return;
      button.disabled = true; shown = first; out.innerHTML = '<p class="hint">Reading the other transaction…</p>';
      let html;
      try { html = globalThis.txCompareHtml(first, await api('/api/v1/intel/tx/' + encodeURIComponent($('txcNet').value) + '/' + encodeURIComponent($('txcHash').value.trim()))); }
      catch (err) { html = `<div class="message error">${e(err.message)}</div>`; }
      finally { button.disabled = false; }
      if (TX === first) out.innerHTML = html;
    });
  });
})();
