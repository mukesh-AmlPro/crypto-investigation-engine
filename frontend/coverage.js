// Supported networks: which product works on which network. Data: GET /api/v1/public/networks (names and capabilities only).
'use strict';
(function () {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COLUMNS = [['explorer', 'Explorer'], ['trace', 'Trace'], ['defi', 'DeFi'], ['monitor', 'Monitor'], ['risk', 'Risk & KYT'], ['cases', 'Cases']];
  const WORD = {yes: 'Yes', limited: 'Limited', no: 'No'};
  function table(items, find) {
    const wanted = find.trim().toLowerCase();
    const rows = items.filter(n => !wanted || `${n.name} ${n.symbol} ${n.id}`.toLowerCase().includes(wanted));
    if (!rows.length) return '<p class="muted">No network matches.</p>';
    return `<div class="scrollx" tabindex="0" role="region" aria-label="Supported networks, scrollable"><table><thead><tr><th scope="col">Network</th>${COLUMNS.map(c => `<th scope="col">${esc(c[1])}</th>`).join('')}</tr></thead><tbody>` +
      rows.map(n => `<tr><th scope="row">${esc(n.name)}<small>${esc(n.symbol)}</small></th>${COLUMNS.map(([k]) => { const v = (n.products || {})[k] || 'no'; return `<td><span class="ck ${v === 'yes' ? 'passed' : v === 'limited' ? 'partial' : ''}">${esc(WORD[v] || v)}</span></td>`; }).join('')}</tr>`).join('') +
      `</tbody></table></div><p class="muted">${rows.length} of ${items.length} networks</p>`;
  }
  globalThis.coverageUi = {table};
  const box = typeof document !== 'undefined' && document.getElementById('coverTable'), find = box && document.getElementById('netFind');
  if (!box) return;
  fetch('/api/v1/public/networks', {credentials: 'omit'}).then(r => { if (!r.ok) throw new Error('unavailable'); return r.json(); }).then(d => {
    const draw = () => { box.innerHTML = table(d.items || [], find.value); };
    find.addEventListener('input', draw); draw();
  }).catch(() => { box.innerHTML = '<p class="muted">The network list is unavailable right now. Please try again later.</p>'; });
}());
