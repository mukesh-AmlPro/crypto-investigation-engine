// AMLPro S5.8.01, S5.9.01, S5.11.01: price feed check, liquidity removals and protocol dependencies, on the Explorer utilities page.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const ADDRESS = /^0x[0-9a-fA-F]{40}$/;
  const who = (net, a) => a ? addrLink(net, a, a) : 'not known';
  const row = (label, html) => `<div style="overflow-wrap:anywhere"><span class="hint">${e(label)}:</span> ${html}</div>`;
  const hints = xs => xs.map(x => `<p class="hint">${e(x)}</p>`).join('');
  const table = (heads, rows) => `<div class="tablewrap"><table><thead><tr>${heads.map(h => `<th scope="col">${e(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const when = v => v ? e(fmtTime(v)) : 'unknown';
  const foot = d => `<p class="hint">Source: ${e(d.source)} · ${e(fmtTime(d.retrieved_at))}</p>`;
  const labels = f => ((f || {}).labels || []).map(l => `${l.label} (${l.classification}, ${l.source})`).join('; ');
  const warning = f => ((f || {}).warning || []).length ? ` <span class="badge b-warn">Check</span> ${e(f.warning.join('; '))}` : '';
  const button = (text, data) => `<button class="btn secondary" type="button" ${Object.entries(data).map(([k, v]) => `data-${k}="${e(v)}"`).join(' ')}>${e(text)}</button>`;
  function span(seconds) {
    if (seconds == null) return 'unknown';
    const s = Number(seconds);
    return s < 120 ? `${s} seconds` : s < 7200 ? `${Math.round(s / 60)} minutes` : s < 172800 ? `${(s / 3600).toFixed(1)} hours` : `${Math.round(s / 86400)} days`;
  }

  // ---------------------------------------------------------------- price feed
  function oracleHtml(d) {
    const f = d.feed, p = d.pool, unit = d.unit ? ' ' + e(d.unit) : '', gap = f.longest_past_gap_seconds, late = gap != null && f.age_seconds != null && f.age_seconds > gap;
    const price = v => v == null ? 'unknown' : `${e(v)}${unit}`, percent = v => v == null ? 'unknown' : `${e(v)}%`;
    return (d.state === 'COMPARED' ? `<p><b>The feed is ${percent(d.difference_percent)} from the pool's average price.</b> When the feed was last updated the difference was ${percent(d.difference_at_update_percent)}.</p>`
      : `<div class="notice"><b>Not compared.</b> ${e(d.reason)}</div>`) +
      table(['Price', 'Value', 'From'], [
        ['Feed ' + e(f.description || 'without a name'), price(f.price), `last update ${when(f.updated_at)}`],
        ...(p ? [["Pool's average now", price(d.twap), p.window_seconds ? `the ${span(p.window_seconds)} before block ${e(d.block)}` : 'not available'],
          ["Pool's average at the feed's update", price(d.twap_at_update), p.window_seconds ? `the ${span(p.window_seconds)} before that update` : 'not available'],
          ["Pool's price now", price(d.pool_price_now), 'can be moved within one block']] : [])]) +
      row('Read at', `block ${e(d.block)} (${when(d.block_time)})`) +
      row("Feed's age", `${span(f.age_seconds)}${late ? ' <span class="badge b-warn">older than usual</span>' : ''}`) +
      row('Longest gap between its last rounds', gap == null ? 'unknown, so whether this age is usual is unknown' : `${span(gap)}, over ${e(f.past_gaps_seconds.length)} rounds. The promised interval is not on the chain.`) +
      row('Raw answer', `${e(f.raw_answer)} with ${e(f.decimals)} decimals, round ${e(f.round)}`) +
      row('Listed in Chainlink\'s Feed Registry', f.in_feed_registry == null ? 'not known (the registry is only on Ethereum, or could not be read)' : f.in_feed_registry ? 'yes' : 'no; the feed may be from someone else') +
      row('Feed contract', who(d.network, f.address)) + row('Feed owner', who(d.network, f.owner)) +
      (p ? row('Pool', `${who(d.network, p.address)}, fee ${e(p.fee_percent)}%`) + row('Made by Uniswap\'s official factory', p.official == null ? 'not known' : p.official ? 'yes' : 'no') +
        row('Pool holds', p.tokens.map(t => `${t.held == null ? 'an unknown amount of' : e(t.held)} ${e(t.symbol || 'unnamed token')}`).join(' and ')) + row('Pool choice', e(d.how_chosen)) : '') +
      (d.assumptions.length ? row('Assumed', e(d.assumptions.join(' '))) : '') + hints([...f.notes, ...d.notes]) + foot(d);
  }

  // ---------------------------------------------------------------- liquidity
  const amounts = (d, xs) => xs.map((v, i) => `${v == null ? 'unknown amount of' : e(v)} ${e(d.tokens[i].symbol || 'unnamed token')}`).join('<br>');
  function liquidityHtml(d) {
    const c = d.created, r = d.read, incomplete = !r.whole_life;
    const after = x => x.seconds_after_creation != null ? `${span(x.seconds_after_creation)} after creation` : x.blocks_after_creation != null ? `${e(x.blocks_after_creation)} blocks after creation` : 'time since creation unknown';
    const none = incomplete ? 'No removal in the blocks that were read. Older blocks are unknown.' : 'No removal since the pool was made.';
    return (incomplete ? `<div class="notice"><b>Not the whole history.</b> Only blocks ${e(r.from_block)} to ${e(r.to_block)} were read.</div>` : `<p>All blocks since the pool was made were read (${e(r.from_block)} to ${e(r.to_block)}).</p>`) +
      `<p><b>${d.removals_total ? `${e(d.removals_total)} removal(s), ${e(d.large_total)} of the ${e(d.looked_up)} looked up took ${e(d.large_percent)}% or more of a reserve.` : none}</b>` +
      `${d.share_unknown_total ? ` The share of ${e(d.share_unknown_total)} is unknown.` : ''}</p>` +
      row('Pool made', c.block == null ? `unknown: ${e(c.reason)}` : `block ${e(c.block)}, ${when(c.time)}, by ${who(d.network, c.by)}`) +
      row('Pool type', `${d.pool.kind === 'v2' ? 'Uniswap V2 pair' : 'Uniswap V3 pool'}${d.pool.factory_official ? '' : ' form, factory not official'}`) + row('Factory', who(d.network, d.pool.factory)) +
      table(['Token', 'Removed', 'Added', 'In the pool now'], d.tokens.map(t => [`${e(t.symbol || 'unnamed token')}<br>${who(d.network, t.address)}`, e(t.removed ?? 'unknown'), e(t.added ?? 'unknown'), e(t.held_now ?? 'unknown')])) +
      row('Came and left within one block', `${e(d.passing_total)} time(s), not counted above`) +
      (d.removals.length ? '<h3>Removals, largest share first</h3>' + table(['Share of the reserve', 'Taken out', 'When', 'Signed by', 'Transaction'], d.removals.map(x => [
        x.share_percent == null ? `unknown: ${e(x.share_unknown)}` : `${e(Number(x.share_percent).toFixed(2))}%${x.large ? ' <span class="badge b-warn">large</span>' : ''}`,
        amounts(d, x.amounts) + (x.adds ? '<br><small class="hint">less what the same transaction put in</small>' : ''), `${when(x.timestamp)}<br><small class="hint">${after(x)}</small>`,
        `${who(d.network, x.signer)}${x.by_creator ? '<br><small>also made the pool</small>' : ''}${x.paid_to && x.paid_to !== x.signer ? `<br><small class="hint">paid to</small> ${who(d.network, x.paid_to)}` : ''}`,
        txLink(d.network, x.tx_hash)])) : '') +
      (d.signers.length ? '<h3>Who signed</h3>' + table(['Address', 'Removals', 'Taken out', 'Known about it'], d.signers.map(s => [`${who(d.network, s.address)}${s.is_creator ? '<br><small>also made the pool</small>' : ''}`, e(s.removals), amounts(d, s.amounts),
        `Labels: ${e(labels(s.facts) || (s.facts ? 'none in AMLPro' : 'not checked'))}<br>Sanctions list: ${e(d.sanctions_checked && s.facts ? s.facts.sanctions : 'not checked')}${warning(s.facts)}`])) : '') +
      `<div class="formrow">${d.older_before == null ? '' : button('Read older blocks', {before: d.older_before})}${d.first_blocks_before == null ? '' : button("Read the pool's first blocks", {before: d.first_blocks_before})}</div>` + hints(d.notes) + foot(d);
  }

  // ---------------------------------------------------------------- dependencies
  const name = n => n.detail || labelOf(n) || n.address.slice(0, 8) + '…' + n.address.slice(-4);
  const labelOf = n => (((n.facts || {}).labels || [])[0] || {}).label;
  function picture(d) {  // one column per step; the table below has the same links as text
    const columns = [], place = {}, W = 250, H = 26, cut = s => s.length > 27 ? s.slice(0, 26) + '…' : s;
    d.nodes.forEach(n => { (columns[n.step] = columns[n.step] || []).push(n); });
    columns.forEach((ns, x) => ns.forEach((n, y) => { place[n.address] = [x * W, y * H]; }));
    const height = Math.max(...columns.map(ns => ns.length)) * H + 4, width = columns.length * W;
    return `<div class="tablewrap"><svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" aria-hidden="true" font-size="11">` +
      d.edges.map(l => [place[l.from], place[l.to], l]).filter(([a, b]) => a && b).map(([a, b, l]) => { const forward = b[0] > a[0], x1 = a[0] + (forward ? 200 : 0), x2 = b[0] + (forward ? 0 : 200);
        return `<path d="M${x1} ${a[1] + 13}C${x1 + (forward ? 25 : -25)} ${a[1] + 13} ${x2 + (forward ? -25 : 25)} ${b[1] + 13} ${x2} ${b[1] + 13}" fill="none" stroke="currentColor" opacity="${l.relation === 'control' ? '.8' : '.25'}"/>`; }).join('') +
      d.nodes.map(n => { const [x, y] = place[n.address]; return `<g transform="translate(${x} ${y + 2})"><rect width="200" height="22" rx="4" fill="var(--panel2, Canvas)" stroke="currentColor" ${n.type === 'unknown' ? 'stroke-dasharray="3 3"' : ''}/><text x="6" y="15" fill="currentColor">${e(cut(`${n.type === 'unknown' ? '?' : n.type.split(',')[0]}: ${name(n)}`))}</text></g>`; }).join('') + '</svg></div>';
  }

  function dependenciesHtml(d) {
    const at = Object.fromEntries(d.nodes.map(n => [n.address, n])), root = d.nodes[0];
    const about = n => `<b>${e(n.type === 'unknown' ? 'unknown' + (n.not_read ? `: ${n.not_read}` : '') : n.type)}</b>${n.detail ? ', ' + e(n.detail) : ''}${n.proxy ? `<br><small class="hint">${e(n.proxy)}</small>` : ''}` +
      `${labels(n.facts) ? `<br>Labels: ${e(labels(n.facts))}` : ''}${warning(n.facts)}${(n.notes || []).map(x => `<br><small class="hint">${e(x)}</small>`).join('')}` +
      `${n.type === 'price feed' ? '<br>' + button('Check this price', {feed: n.address}) : ''}`;
    const later = d.edges.filter(l => l.from !== d.address), names = {code: 'its code', control: 'who controls it', 'price source': 'a price source', token: 'a token', contract: 'another contract'};
    const links = xs => table(['Address', 'names', 'as', 'What that is', 'Read from'], xs.map(l => [who(d.network, l.from) + `<br><small class="hint">${e(name(at[l.from]))}</small>`, who(d.network, l.to), e(names[l.relation] || l.relation), about(at[l.to]), e(l.how.join(', '))]));
    return `<p><b>${e(d.nodes.length - 1)} addresses found within ${e(d.depth)} step(s).</b> ${e(Object.entries(d.types).map(([k, v]) => `${k}: ${v}`).join('; '))}.</p>` +
      `<div class="notice">This list is not complete. ${d.unknown_total ? `What ${e(d.unknown_total)} of these addresses are is unknown.` : ''}</div>` + row('Start', `${who(d.network, d.address)} ${about(root)}`) +
      row('Read at', `blocks ${e(d.read.from_block)} to ${e(d.read.to_block ?? 'unknown')}`) + picture(d) + '<p class="hint">Dashed boxes are unknown. Dark lines are control.</p>' +
      links(d.edges.filter(l => l.from === d.address)) + (later.length ? `<details><summary style="min-height:24px">${e(later.length)} links of the addresses above</summary>${links(later)}</details>` : '') +
      row('Sanctions list', d.sanctions_checked ? 'checked for every address here; a match is shown beside it' : 'not checked') + hints(d.notes) + foot(d);
  }

  // ---------------------------------------------------------------- the three cards
  const field = (id, label, hint, need) => `<input class="field" id="${id}" aria-label="${label}" placeholder="${hint}" style="flex:1 1 260px;min-width:0" maxlength="42"${need ? ' required' : ''}>`;
  const CARDS = {
    oracle: {title: 'Price feed check', text: 'Compares a Chainlink price feed with the average price in a Uniswap V3 pool at the same block, and shows how old the feed is', go: 'Compare', wait: 'Reading the feed and the pool…', html: oracleHtml,
      fields: field('oracleAddress', 'Price feed address', 'Price feed address (0x…)', true) + field('oraclePool', 'Uniswap V3 pool address, optional', 'Uniswap V3 pool (optional)'),
      query() { const p = $('oraclePool').value.trim(); if (p && !ADDRESS.test(p)) throw Error('Enter the pool as 0x followed by 40 hexadecimal characters, or leave it empty.'); return p ? '?pool=' + encodeURIComponent(p) : ''; }},
    liquidity: {title: 'Liquidity taken out of a pool', text: 'Removals from a Uniswap V2 or V3 pool: the share of the reserves, who signed, and how long after the pool was made', go: 'Read removals', wait: "Reading the pool's events. This can take one to two minutes…", html: liquidityHtml,
      fields: field('liquidityAddress', 'Pool address', 'Pool address (0x…)', true), query: before => before == null ? '' : '?before=' + encodeURIComponent(before)},
    dependencies: {title: 'What a protocol depends on', text: 'Contracts, price feeds, admins, timelocks and tokens that a protocol contract names on the chain', go: 'Read dependencies', wait: 'Reading the contracts. This can take up to a minute…', html: dependenciesHtml,
      fields: field('dependenciesAddress', 'Protocol contract address', 'Protocol contract address (0x…)', true) + '<select class="field" id="dependenciesDepth" aria-label="Steps"><option value="1">1 step</option><option value="2" selected>2 steps</option><option value="3">3 steps</option></select>',
      query: () => '?depth=' + encodeURIComponent($('dependenciesDepth').value)}};
  const seq = {}, shown = {};

  async function run(kind, extra) {
    const card = CARDS[kind], out = $(kind + 'Out'), again = extra !== undefined && shown[kind], mine = seq[kind] = (seq[kind] || 0) + 1, buttons = document.querySelectorAll(`#${kind}Card button[type=submit]`);
    const net = again ? again.network : $(kind + 'Net').value, address = again ? again.pool.address : $(kind + 'Address').value.trim(), fail = text => { out.innerHTML = `<div class="message error">${e(text)}</div>`; };
    if (!(card.valid || ADDRESS).test(address)) return fail(card.invalid || 'Enter an address: 0x followed by 40 hexadecimal characters.');
    let query;
    try { query = card.query(extra); } catch (err) { return fail(err.message); }
    buttons.forEach(b => { b.disabled = true; });
    out.innerHTML = `<div class="message">${e(card.wait)}</div>`;
    try {
      const d = card.request ? await card.request(net, address, query) : await api((card.url ? card.url(net, address) : `/api/v1/intel/defi/${encodeURIComponent(net)}/${kind}/${encodeURIComponent(address)}`) + query);
      if (mine === seq[kind]) { shown[kind] = d; out.innerHTML = `<div class="message" style="overflow-wrap:anywhere">${card.html(d)}</div>`; }
    } catch (err) { if (mine === seq[kind]) fail(err.message); }
    finally { if (mine === seq[kind]) buttons.forEach(b => { b.disabled = false; }); }
  }

  function fillNetworks() {
    if (typeof NETS === 'undefined') return;
    const options = nets => nets.map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join('');
    Object.keys(CARDS).forEach(kind => { if ($(kind + 'Net')) $(kind + 'Net').innerHTML = options(NETS.filter(n => CARDS[kind].all || n.family === 'EVM')); });
  }

  document.addEventListener('DOMContentLoaded', () => {
    const page = document.querySelector('.page[data-page="utilities"]');
    if (!page || document.getElementById('oracleCard')) return;
    Object.entries(CARDS).forEach(([kind, c]) => ((c.page && document.querySelector(`.page[data-page="${c.page}"]`)) || page).insertAdjacentHTML('beforeend', `<div class="card mt" id="${kind}Card"><div class="sectionhead"><div><h2>${c.title}</h2><small>${c.text}</small></div><span class="badge">READ ONLY</span></div>` +
      `<form id="${kind}Form" class="formrow"><select class="field" id="${kind}Net" aria-label="Network"></select>${c.fields}<button class="btn" type="submit">${c.go}</button></form><div id="${kind}Out" class="mt" role="status" aria-live="polite"></div></div>`));
    fillNetworks();
    window.addEventListener('amlpro:networks-ready', fillNetworks);
    Object.keys(CARDS).forEach(kind => $(kind + 'Form').addEventListener('submit', event => { event.preventDefault(); run(kind); }));
    Object.entries(CARDS).forEach(([kind, c]) => { if (c.click) $(kind + 'Out').addEventListener('click', event => c.click(event, shown[kind])); });
    $('liquidityOut').addEventListener('click', event => { const b = event.target.closest('[data-before]'); if (b) run('liquidity', b.dataset.before); });
    $('dependenciesOut').addEventListener('click', event => {
      const b = event.target.closest('[data-feed]');
      if (!b) return;
      $('oracleNet').value = shown.dependencies.network; $('oracleAddress').value = b.dataset.feed; $('oraclePool').value = '';
      $('oracleCard').scrollIntoView({block: 'start'}); run('oracle');
    });
  });
  globalThis.protocolChecksUi = {oracleHtml, liquidityHtml, dependenciesHtml, run, CARDS, kit: {e, who, row, hints, table, when, foot, labels, span, field}};  // protocolfacts.js adds its cards before the page is ready
})();
