// AMLPro S7.17: wallets that buy and sell again and again in one pool.
'use strict';
(function () {
  const e = s => escapeHtml(s), unit = (d, i) => e(d.tokens[i].symbol || 'unnamed token'), when = v => v ? e(fmtTime(v)) : 'unknown time';
  const known = f => { const l = ((f || {}).labels || []).map(x => `${x.label} (${x.classification})`).join('; '), w = ((f || {}).warning || []).join('; '); return (l ? e(l) : f ? 'no label in AMLPro' : 'not checked') + (w ? `<br><span class="badge b-warn">Check</span> ${e(w)}` : ''); };
  globalThis.roundTradesHtml = function (d) {
    if (!d.trades) return `<p>No trade could be read, so nothing is known about who trades here.</p>${d.notes.map(n => `<p class="hint">${e(n)}</p>`).join('')}`;
    const share = d.going_round_share_percent;
    return `<p><b>${share == null ? 'Too few trades for a share.' : `${e(share)}% of the ${unit(d, 0)} volume was signed by ${e(d.going_round)} wallet${d.going_round === 1 ? '' : 's'} that go round.`}</b> Read: the newest ${e(d.trades)} trades by ${e(d.signers)} wallets, ${when(d.from_time)} to ${when(d.to_time)}, blocks ${e(d.from_block)} to ${e(d.to_block)}.</p>` +
      `<p class="hint">Volume read: ${e(d.volume[0] ?? 'unknown')} ${unit(d, 0)} and ${e(d.volume[1] ?? 'unknown')} ${unit(d, 1)}.</p>` +
      `<div class="tablewrap">${table(['Wallet', 'Bought', 'Sold', `Moved (${d.tokens[0].symbol || 'first token'})`, 'Kept', 'Known about it'], d.people.map(p => [`<span style="word-break:break-all">${addrLink(d.network, p.address, p.address)}</span>${p.round ? '<br><span class="badge b-warn">goes round</span>' : ''}`,
        e(p.bought), e(p.sold), e(p.moved[0] ?? 'unknown'), `${e(p.kept_percent)}%`, known(p.facts)]))}</div>` + (d.signers > d.people.length ? `<p class="hint">${e(d.signers - d.people.length)} more wallets are not listed.</p>` : '') +
      (d.sanctions_checked ? '' : '<p class="hint">No sanctions list was checked.</p>') + d.notes.map(n => `<p class="hint">${e(n)}</p>`).join('') + `<p class="hint">Source: ${e(d.source)} · ${e(fmtTime(d.retrieved_at))}</p>`;
  };
  document.addEventListener('DOMContentLoaded', () => {
    const page = document.querySelector('.page[data-page="utilities"]');
    if (!page) return;
    page.insertAdjacentHTML('beforeend', '<div class="card mt" id="roundCard"><div class="sectionhead"><div><h2>Who trades back and forth</h2><small>The newest trades of a Uniswap V2 or V3 pool: wallets that buy and sell again and again and keep almost nothing</small></div><span class="badge">READ ONLY</span></div>' +
      '<form id="roundForm" class="formrow"><select class="field" id="roundNet" aria-label="Network"></select><input class="field" id="roundAddress" aria-label="Pool address" placeholder="Pool address (0x…)" style="flex:1 1 260px;min-width:0" maxlength="42" required><button class="btn" type="submit">Read trades</button></form><div id="roundOut" class="mt" role="status" aria-live="polite"></div></div>');
    const fill = () => { if (typeof NETS !== 'undefined') $('roundNet').innerHTML = NETS.filter(n => n.family === 'EVM').map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join(''); };
    fill();
    window.addEventListener('amlpro:networks-ready', fill);
    $('roundForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const button = ev.target.querySelector('button'), out = $('roundOut'), address = $('roundAddress').value.trim();
      if (!/^0x[0-9a-fA-F]{40}$/.test(address)) { out.innerHTML = '<div class="message error">Enter an address: 0x followed by 40 hexadecimal characters.</div>'; return; }
      button.disabled = true; out.innerHTML = '<div class="message">Reading the trades and their signers. This can take up to a minute…</div>';
      try { out.innerHTML = globalThis.roundTradesHtml(await api(`/api/v1/intel/defi/${encodeURIComponent($('roundNet').value)}/round-trades/${encodeURIComponent(address)}`)); }
      catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { button.disabled = false; }
    });
  });
})();
