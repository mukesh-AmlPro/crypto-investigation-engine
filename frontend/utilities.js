// AMLPro: Explorer utilities page (issue #141): offline call-data decoder and validated explorer links.
// The page is built here (no inline script; CSP-safe) and registered with the shared router.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const anchor = document.querySelector('.page[data-page="transaction"]');
  if (!anchor) return;
  const page = document.createElement('section');
  page.className = 'page';
  page.dataset.page = 'utilities';
  page.innerHTML = `
<div class="card"><div class="sectionhead"><div><h2>Block lookup</h2><small>Current provider header and transaction count by height</small></div></div>
<form id="utBlockForm" class="formrow"><label>Network <select class="field" id="utBlockNet" required></select></label>
<label>Block height <input class="field" id="utBlockHeight" type="number" min="0" max="9007199254740991" step="1" required></label>
<button class="btn" id="utBlockBtn" type="submit" disabled>Look up block</button></form>
<div id="utBlockOut" class="mt" role="status" aria-live="polite"></div></div>
<div class="card mt"><div class="sectionhead"><div><h2>Incident example transactions</h2><small>Publicly documented exploit transactions to practise investigation on real data</small></div><span class="badge">SOURCE-PINNED</span></div>
<div id="utIncidents" role="status" aria-live="polite"><p class="hint">Open Explorer utilities to load the examples.</p></div></div>
<div class="card mt"><div class="sectionhead"><div><h2>Call data decoder</h2><small>Offline · standard ERC-20 / ERC-721 / ERC-1155 / EIP-2612 / Safe interfaces, or an ABI you paste</small></div><span class="tag">OFFLINE</span></div>
<form id="utDecodeForm" class="grid" style="gap:10px">
<label style="display:grid;gap:6px">EVM call data (hex)<textarea class="field" id="utCalldata" rows="4" style="width:100%;box-sizing:border-box;font-family:monospace" maxlength="131074" placeholder="0xa9059cbb…" spellcheck="false" required></textarea></label>
<details><summary class="hint">Optional: contract ABI (JSON array) for non-standard functions</summary><textarea class="field mt" id="utAbi" rows="4" style="width:100%;box-sizing:border-box;font-family:monospace" spellcheck="false" placeholder='[{"type":"function","name":"…","inputs":[…]}]'></textarea></details>
<div class="formrow"><button class="btn" type="submit" id="utDecodeBtn">Decode</button></div></form>
<div id="utDecodeOut" class="mt"></div>
<p class="hint">Unknown selectors are reported as unknown and never guessed. Decoding shows what a call asks for; it does not prove that it executed or succeeded.</p></div>
<div class="card mt"><div class="sectionhead"><div><h2>Public explorer link</h2><small>Built only from a value that passes the network's own validation</small></div></div>
<form id="utLinkForm" class="formrow"><select class="field" id="utNet" aria-label="Network"></select>
<select class="field" id="utKind" aria-label="Kind"><option value="address">Address</option><option value="tx">Transaction</option></select>
<input class="field" id="utValue" placeholder="Address or transaction hash" style="flex:1;min-width:0" maxlength="200" required>
<button class="btn secondary" type="submit">Get link</button></form>
<div id="utLinkOut" class="mt"></div></div>
<div class="card mt"><div class="sectionhead"><div><h2>Proxy contract check</h2><small>Is this contract a proxy? Which implementation and admin does it point to? Standard EIP-1967 / 1822 / 1167 / Safe patterns, read live from the network</small></div><span class="badge">READ ONLY</span></div>
<form id="utProxyForm" class="formrow"><select class="field" id="utProxyNet" aria-label="EVM network"></select>
<input class="field" id="utProxyAddr" placeholder="Contract address (0x…)" style="flex:1;min-width:0" maxlength="42" required>
<button class="btn" type="submit" id="utProxyBtn">Check proxy</button></form>
<div id="utProxyOut" class="mt"></div></div>`;
  anchor.after(page);
  const nav = document.getElementById('mainNav');
  if (nav) {
    const link = document.createElement('a');
    link.href = '#utilities';
    link.textContent = '⚒ Explorer utilities';
    nav.appendChild(link);
  }
  if (typeof PAGE_TITLES === 'object') PAGE_TITLES.utilities = 'Explorer utilities';

  function fillNetworks() {
    const sel = $('utNet');
    if (sel.options.length || !Array.isArray(NETS) || !NETS.length) return;
    sel.innerHTML = NETS.map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join('');
    $('utProxyNet').innerHTML = NETS.filter(n => n.family === 'EVM').map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join('');
    const blockNetworks = NETS.filter(n => n.capabilities?.includes('block'));
    $('utBlockNet').innerHTML = blockNetworks.map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join('');
    $('utBlockBtn').disabled = !blockNetworks.length;
    if (!blockNetworks.length) $('utBlockOut').textContent = 'Block lookup is unavailable on the enabled networks.';
  }
  let incidentsLoaded = false;
  async function loadIncidents() {
    const onPage = typeof location !== 'undefined' && location.hash === '#utilities';
    if (incidentsLoaded || !onPage) return;
    incidentsLoaded = true;
    const out = $('utIncidents');
    out.textContent = 'Loading incident examples…';
    try {
      const pack = await api('/api/v1/intel/utilities/incident-examples');
      const name = id => (Array.isArray(NETS) && NETS.find(n => n.id === id)?.name) || id;
      const rows = (pack.entries || []).map(x =>
        `<li class="mt"><b>${e(x.date)} · ${e(x.incident)}</b> <span class="tag">${e(name(x.network))}</span><br>` +
        `<small>${e(x.source_classification)} · ${e(x.role)}</small><br>` +
        `<button type="button" class="btn secondary mono" style="overflow-wrap:anywhere;text-align:left" data-net="${e(x.network)}" data-tx="${e(x.tx_hash)}" data-tx-open="investigation" ` +
        `aria-label="Investigate ${e(x.incident)} transaction ${e(x.tx_hash)}">${e(x.tx_hash)}</button>` +
        `<br><small class="hint">Observed in block ${e(x.observed?.block ?? 'unknown')} · <a href="${e(x.source_url)}" target="_blank" rel="noopener noreferrer">source analysis</a>` +
        (x.note ? ` · ${e(x.note)}` : '') + '</small></li>').join('');
      out.innerHTML = (rows ? `<ul style="list-style:none;padding:0;margin:0">${rows}</ul>` : '<p class="hint">No incident examples are available on the enabled networks.</p>') +
        (pack.hidden_on_disabled_networks ? `<p class="hint">${e(pack.hidden_on_disabled_networks)} example(s) hidden because their network is disabled.</p>` : '') +
        `<p class="hint mt">${e(pack.analyst_notes)}</p>` +
        `<p class="hint">Source: <a href="${e(pack.source_repository)}" target="_blank" rel="noopener noreferrer">DeFiHackLabs</a> at commit <span class="mono">${e(String(pack.source_commit).slice(0, 12))}</span> (${e(pack.license)}) · verified ${e(pack.verified_at)} with ${e(pack.verified_with)}.</p>`;
    } catch (err) {
      incidentsLoaded = false;
      out.innerHTML = `<div class="message error">${e(err.message)}</div>`;
    }
  }
  $('utIncidents').addEventListener('click', ev => {
    const button = ev.target.closest('button[data-net][data-tx][data-tx-open="investigation"]');
    if (!button) return;
    ev.preventDefault();
    ev.stopPropagation();
    investigateTx(button.dataset.net, button.dataset.tx);
  });
  window.addEventListener('hashchange', () => { if (location.hash === '#utilities') { fillNetworks(); loadIncidents(); } });
  window.addEventListener('amlpro:networks-ready', () => { fillNetworks(); loadIncidents(); });
  document.addEventListener('DOMContentLoaded', () => setTimeout(() => { fillNetworks(); loadIncidents(); }, 0));

  function argValue(v) {
    if (Array.isArray(v)) return v.length ? v.map(argValue).join('<br>') : '[]';
    return `<code style="word-break:break-all;overflow-wrap:anywhere">${e(String(v))}</code>`;
  }

  $('utBlockOut').addEventListener('click', ev => {
    const button = ev.target.closest('button[data-net][data-tx][data-tx-open="investigation"]');
    if (!button) return;
    ev.preventDefault();
    ev.stopPropagation();
    // investigateTx (intel.js) switches to #transaction and fills the form itself.
    investigateTx(button.dataset.net, button.dataset.tx);
  });

  $('utBlockForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const out = $('utBlockOut'), button = $('utBlockBtn'), net = $('utBlockNet').value;
    const height = $('utBlockHeight').value;
    button.disabled = true;
    out.textContent = 'Looking up the block…';
    try {
      const block = await api(`/api/v1/chains/${encodeURIComponent(net)}/block/${encodeURIComponent(height)}`);
      const fields = [
        ['Block hash', block.block_hash], ['Previous block hash', block.previous_hash ?? 'Unavailable'],
        ['Time', block.timestamp ? fmtTime(block.timestamp) : 'Unavailable'],
        ['Transactions', block.transaction_count ?? 'Unavailable'],
      ];
      const hashes = block.transaction_hashes || [];
      const transactions = hashes.length
        ? `<h4>Provider transaction sample</h4><p class="hint">Showing ${hashes.length} of ${e(block.transaction_count ?? 'unknown')} transactions. Open a hash to inspect its details.</p><ul>` +
          hashes.map(hash => `<li><button type="button" class="btn secondary mono" data-net="${e(net)}" data-tx="${e(hash)}" data-tx-open="investigation">${e(hash)}</button></li>`).join('') + '</ul>'
        : (block.transaction_count === 0 ? '' : '<p class="hint">Transaction identifiers are unavailable for this block lookup.</p>');
      out.innerHTML = `<h3>Block ${e(block.height)}</h3><dl>` + fields.map(([key, value]) =>
        `<dt>${e(key)}</dt><dd style="overflow-wrap:anywhere">${e(value)}</dd>`).join('') +
        `</dl><p class="hint">Source: ${e(block.source)} · Retrieved: ${e(fmtTime(block.retrieved_at))}</p>` +
        `<p class="hint">${e(block.coverage_note)}</p>` + transactions;
    } catch (err) {
      out.innerHTML = `<div class="message error">${e(err.message)}</div>`;
    } finally { button.disabled = false; }
  });

  $('utDecodeForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const out = $('utDecodeOut'), btn = $('utDecodeBtn');
    let abi = null;
    const abiText = $('utAbi').value.trim();
    if (abiText) {
      try { abi = JSON.parse(abiText); } catch { out.innerHTML = '<div class="message error">The ABI is not valid JSON.</div>'; return; }
      if (!Array.isArray(abi)) { out.innerHTML = '<div class="message error">The ABI must be a JSON array.</div>'; return; }
    }
    btn.disabled = true;
    try {
      const d = await api('/api/v1/intel/utilities/decode-calldata', {method: 'POST', body: JSON.stringify({calldata: $('utCalldata').value.trim(), abi})});
      if (d.status !== 'decoded') {
        out.innerHTML = `<div class="message">${d.selector ? `Selector <code>${e(d.selector)}</code>${d.signature ? ` · ${e(d.signature)}` : ''} — ` : ''}${e(d.explanation)}</div>`;
        return;
      }
      const rows = d.arguments.map(a => `<div style="padding:8px 0;border-top:1px solid var(--line);min-width:0">` +
        `<div><strong>${e(a.name)}</strong> <span class="hint">${e(a.type)}</span></div><div style="overflow-wrap:anywhere">${argValue(a.value)}</div></div>`).join('');
      out.innerHTML = `<p><strong>${e(d.function)}</strong> <span class="tag">${e(d.standard || d.source)}</span> <code>${e(d.selector)}</code><br><span class="hint">${e(d.signature)}</span></p>` +
        (rows || '<p class="hint">No arguments.</p>') +
        (d.notes || []).map(n => `<p class="hint">• ${e(n)}</p>`).join('');
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { btn.disabled = false; }
  });

  $('utLinkForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    fillNetworks();
    const out = $('utLinkOut');
    try {
      const d = await api(`/api/v1/intel/utilities/explorer-links/${encodeURIComponent($('utNet').value)}/${encodeURIComponent($('utKind').value)}/${encodeURIComponent($('utValue').value.trim())}`);
      out.innerHTML = (d.links.length ? d.links.map(l => `<p style="overflow-wrap:anywhere"><a href="${e(l.url)}" target="_blank" rel="noopener noreferrer nofollow">${e(l.url)}</a></p>`).join('') : '') +
        `<p class="hint">${e(d.note)}</p>`;
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  });

  $('utProxyForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    fillNetworks();
    const out = $('utProxyOut'), btn = $('utProxyBtn'), net = $('utProxyNet').value;
    btn.disabled = true; out.innerHTML = '<p class="hint">Reading bytecode and storage slots…</p>';
    try {
      const d = await api(`/api/v1/intel/proxy/${encodeURIComponent(net)}/${encodeURIComponent($('utProxyAddr').value.trim())}`);
      const row = (k, v) => v ? `<div><small>${e(k)}</small><b>${addrLink(net, v)}</b></div>` : '';
      out.innerHTML = (!d.is_contract ? `<div class="message">${e(d.note || 'Not a contract.')}</div>` :
        `<p><span class="badge ${d.is_proxy ? 'b-warn' : 'b-ok'}">${d.is_proxy ? 'PROXY' : 'NOT A STANDARD PROXY'}</span> ${d.proxy_type ? '<b>' + e(d.proxy_type) + '</b>' : ''} · ${e(d.bytecode_bytes)} bytes of code</p>` +
        `<div class="kv">${row('Implementation', d.implementation)}${row('Admin (can upgrade)', d.admin)}${row('Beacon', d.beacon)}</div>` +
        (d.evidence || []).map(x => `<p class="hint">✓ ${e(x)}</p>`).join('')) +
        `<p class="hint">Source: ${e(d.source)} · ${e(d.method)} · Retrieved: ${e(fmtTime(d.retrieved_at))}</p>` + (d.limitations || []).map(x => `<p class="hint">• ${e(x)}</p>`).join('');
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { btn.disabled = false; }
  });
})();
