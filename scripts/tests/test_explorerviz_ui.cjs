'use strict';
// S12.21.02 Explorer wallet dashboard: built from the retrieved profile, escaped, honest about sample coverage.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const root = path.join(__dirname, '../../frontend');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
function load() {
  const ctx = {window: {}, document: {addEventListener() {}}, escapeHtml: esc, fmtTime: v => v || '—', badgeClass: b => 'badge b-' + b, short: s => String(s).slice(0, 8),
    addrLink: (n, a) => `<span data-investigate="${esc(a)}">${esc(a)}</span>`, txLink: (n, h) => `<span>${esc(h)}</span>`, console};
  vm.runInNewContext(fs.readFileSync(path.join(root, 'explorerviz.js'), 'utf8'), ctx);
  return ctx.window.__explorerviz.views;
}
const rows = [
  {direction: 'in', from_address: 'F1', to_address: 'W', amount: '2', asset: 'ETH', timestamp: '2026-12-01T03:00:00Z', tx_hash: 'h1'},
  {direction: 'out', from_address: 'W', to_address: 'X', amount: '1', asset: 'USDT', timestamp: '2026-12-02T15:00:00Z', tx_hash: 'h2'},
  {direction: 'in', from_address: 'F2', to_address: 'W', amount: '5', asset: 'ETH', timestamp: '2026-12-03T15:30:00Z', tx_hash: 'h3'}];
const p = {network: 'ethereum', network_name: 'Ethereum', address: 'W', balance: {balance: '3', asset: 'ETH'}, transaction_count_in_sample: 3,
  coverage: {complete_history: false}, risk: {score: 72, band: 'High'}, sanctions: {classification: 'No match'}, exposure: {direct_sanctioned: [], direct_high_risk: ['X']},
  labels: [{label: '<script>x</script>'}], volumes: [{asset: 'ETH', in_count: 2, out_count: 0}, {asset: 'USDT', in_count: 0, out_count: 1}],
  counterparties: [{address: 'F1', in_count: 1, out_count: 0, interactions: 1, labels: [{label: 'Exchange'}]}, {address: 'X', in_count: 0, out_count: 1, interactions: 1, sanctions: 'Confirmed match'}]};

test('profile strip shows score, sample wording and escaped flags', () => {
  const v = load(); const s = v.strip(p);
  assert.match(s, /72<\/span>/); assert.match(s, /retrieved sample/); assert.match(s, /1 high-risk counterparty/);
  assert.doesNotMatch(s, /<script>/);
});
test('earliest funding is the oldest incoming transfer and says it is a sample', () => {
  const f = load().funding(p, rows); assert.match(f, /F1/); assert.match(f, /2 ETH/); assert.match(f, /older history may exist/);
});
test('asset mix counts transfers and never sums amounts across assets', () => {
  const d = load().donut(p); assert.match(d, />3<\/text>/); assert.match(d, /66.7%/); assert.match(d, /not added together/);
});
test('heatmap buckets by UTC weekday and hour; map marks sanctioned counterparties', () => {
  const v = load(); const h = v.heatmap(rows); assert.match(h, /3 dated transfers/); assert.match(h, /Wed 15:00 UTC: 1/);
  assert.match(v.cpMap(p), /xv-cp bad/); assert.match(v.cpMap(p), /xv-cp lab/);
  assert.match(v.activity(rows), /Transfers per day/);
});
test('timeline names first, largest, busiest and latest transfer and never compares assets', () => {
  const v = load(), m = v.milestones(p, [...rows, {...rows[1], amount: '900', tx_hash: 'h4', asset: '<b>', timestamp: '2026-12-03T16:00:00Z'}]);
  assert.match(m, /First transfer[\s\S]*Largest ETH transfer: 5[\s\S]*Busiest day: 2 transfers|Busiest day: 2 transfers[\s\S]*Largest ETH transfer: 5/); assert.match(m, /Latest transfer<\/b> <span>h4/); assert.doesNotMatch(m, /<b>:|900/);
  assert.equal(v.milestones(p, rows.slice(0, 1)), '');
  assert.match(v.strip({...p, volumes: [{asset: 'ETH', incoming: '7', outgoing: '2', in_count: 2, out_count: 0}]}), /Received \/ sent \(retrieved sample\)<\/small><b>7 \/ 2 ETH/); assert.doesNotMatch(v.strip(p), /Received/);
});
test('empty profile shows guidance', () => {
  const v = load(); assert.match(v.activity([]), /No dated transfers/); assert.match(v.cpMap({...p, counterparties: []}), /No counterparties/);
});
test('explorer dashboard script loads after intel.js', () => {
  const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8'); assert.ok(html.indexOf('src="explorerviz.js"') > html.indexOf('src="intel.js"'));
});

test('native strip ignores a token impersonating the network coin', () => {
  const fake = {asset: 'ETH', contract: 'TOKEN', incoming: '999', outgoing: '5'};
  const strip = load().strip;
  assert.doesNotMatch(strip({...p, volumes: [fake]}), /Received/);
  assert.match(strip({...p, volumes: [fake, {asset: 'ETH', incoming: '3', outgoing: '7'}]}), /3 \/ 7 ETH/);
});

test('milestones use a single instrument and distinguish large values beyond float precision', () => {
  const balances = ['10000000000000000000000000.1', '10000000000000000000000000.2', '90000000000000000000000000'];
  const sample = rows.map((t, i) => ({...t, asset: 'AAA', contract: i === 2 ? 'MINT' : 'Mint',
    tx_hash: 'move-' + i, amount: balances[i]}));
  const m = load().milestones(p, sample);
  assert.match(m, /Largest AAA.*Mint.*transfer:.*<\/b> <span>move-1<\/span>/);
  assert.doesNotMatch(m, /Largest [^<]*<\/b> <span>move-2/);
  const nfts = sample.map((t, i) => ({...t, contract: 'Mint', token_id: i === 2 ? '1' : 0}));
  assert.match(load().milestones(p, nfts), /Largest AAA.*#0.*transfer:.*<\/b> <span>move-1/);
});

test('undated, non-settled and invalid rows cannot become funding evidence', () => {
  const ignored = [{status: 'pending'}, {status: ' REVERTED '}, {flags: ['zero_value']}, {amount: '0'},
    {amount: 'Infinity'}, {amount: '4x'}, {timestamp: 'invalid'}, {kind: 'nft', contract: 'N'}]
    .map(extra => ({...rows[0], ...extra}));
  const v = load();
  assert.doesNotMatch(v.funding(p, ignored), /F1/);
  assert.match(v.funding(p, [...ignored, {...rows[2], token_id: 0, contract: '<mint>'}]), /F2/);
  assert.equal(v.milestones(p, ignored), '');
  const mix = v.donut({volumes: [{asset: 'X', contract: '<mint>', token_id: 0, in_count: 1}]});
  assert.match(mix, /#0/);
  assert.match(mix, /&lt;mint&gt;/);
  assert.doesNotMatch(mix, /<mint>/);
});
