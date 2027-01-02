'use strict';
// S3.19.01-.03 and S5.12.03: explained expansion, saved filters and view, replay order, signer history. TEST FIXTURE data.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const read = name => readFileSync(join(__dirname, '../../frontend', name), 'utf8');
const flow = read('flow.js'), pro = read('flowpro.js'), page = read('index.html');
const cut = (s, from, to) => { const a = s.indexOf(from), b = s.indexOf(to, a); assert.ok(a >= 0 && b > a, from); return s.slice(a, b); };
const escapeHtml = v => String(v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

const W = '0xw';
function canvas(infos = {}, options = {}) {
  const FC = {net: 'eth', nodes: new Map(), tx: new Map(), cache: new Map(), expanded: new Map()};
  const code = cut(flow, 'const FC_BAD_CATEGORIES', 'const FC_COLOURS') + cut(flow, 'const fcNum', '// ------------------------------------------------------------------ state') +
    cut(flow, 'function fcAddTransfers', '// EVM addresses are') + cut(flow, 'function fcTransfer(', 'function fcEvidenceGaps') +
    cut(flow, 'function fcRiskOk(', 'function fcVisibleTx(') + cut(flow, '// Which counterparties an expansion adds', 'async function fcExpand(');
  const show = {fcAsset: {value: ''}, fcMin: {value: ''}, fcFrom: {value: ''}, fcTo: {value: ''}, fcRisk: {value: ''}, ...options.show};
  const make = new Function('FC', 'fcInfo', 'fcOptFilter', 'fcEnsureNode', 'escapeHtml', 'short', 'fcAddr', '$', code + '; return {fcRankCounterparties, fcExpansionPlan, fcApplyExpansion, fcExpansionHtml};');
  const ensure = (net, address) => { const id = net + '|' + address; if (!FC.nodes.has(id)) FC.nodes.set(id, {id, net, address, ...infos[address]}); return FC.nodes.get(id); };
  ensure('eth', W);
  return {FC, ...make(FC, (net, a) => infos[a] || {}, options.filter || (l => l), ensure, escapeHtml, a => a, a => a, id => show[id])};
}
let hash = 0;
const out = (to, amount, asset = 'USDT', extra = {}) => ({from_address: W, to_address: to, amount: String(amount), asset, contract: '0x' + asset, tx_hash: 'h' + hash++, ...extra});
const INFO = {'0xbad': {sanctions: 'Confirmed sanctions address match'}, '0xscam': {labels: [{label: 'Scam <b>', category: 'scam'}]}, '0xshop': {labels: [{label: 'Shop', category: 'exchange'}]}};

test('expansion puts flagged first, then labelled, then the largest of each token, and says why', () => {
  const c = canvas(INFO);
  const rows = c.fcRankCounterparties([out('0xa', 900), out('0xb', 1000), out('0xc', 500), out('0xd', 2, 'ETH'), out('0xe', 1, 'ETH'), out('0xshop', 1),
    out('0xscam', 1), out('0xbad', 1), {from_address: '0xz', to_address: W, amount: '9', asset: 'USDT'}], W, 'out', a => INFO[a]);
  assert.deepEqual(rows.map(r => r.address), ['0xbad', '0xscam', '0xshop', '0xb', '0xd', '0xa', '0xe', '0xc']);
  assert.match(rows[0].why, /^sanctions screening: Confirmed/); assert.match(rows[1].why, /high-risk label: Scam/);
  assert.match(rows[4].why, /^number 1 of 2 by ETH total \(2\)$/);
});

test('a token that borrows a known symbol earns no place, and the same symbol on two contracts is not added up', () => {
  const c = canvas();
  const rows = c.fcRankCounterparties([out('0xfake', 1e9, 'USDT', {contract: '0xother', flags: ['unlisted_token_contract']}), out('0xa', 5), out('0xa', 7, 'USDT', {contract: '0xsecond'}),
    out('0xb', 6), out('0xnone', 'abc'), out('0xscrambled', 99, 'UDST')], W, 'out', () => ({}));
  assert.deepEqual(rows.map(r => r.address), ['0xb', '0xa', '0xfake', '0xnone', '0xscrambled']);
  assert.match(rows[2].why, /could not be ranked/);
  assert.match(c.fcRankCounterparties([out('0xl', 5, 'USDT', {flags: ['lookalike_address']})], W, 'out', () => ({}))[0].why, /check it carefully/);
});

test('transfers marked as spam earn no place by amount, whatever their symbol (S3.19.01)', () => {
  const c = canvas(), into = (from, amount, asset, flags) => ({from_address: from, to_address: W, amount: String(amount), asset, contract: '0x' + asset, tx_hash: 's' + hash++, flags});
  const rows = c.fcRankCounterparties([into('0xdust', 1e9, 'PEPE', ['dust_token']), into('0xad', 5e8, 'Claim', ['advert_token']), into('0xlook', 7e7, 'USDT', ['lookalike_token']),
    into('0xzero', 0, 'USDT', ['zero_value']), into('0xa', 5, 'USDT'), into('0xb', 4, 'USDT')], W, 'in', () => ({}));
  assert.deepEqual(rows.slice(0, 2).map(r => r.address), ['0xa', '0xb']);
  for (const r of rows.slice(2)) assert.match(r.why, /marked as possible spam/);
});

test('an incoming token that only one address sent waits behind the others, and is still listed', () => {
  const c = canvas(), into = (from, amount, asset, contract = '0x' + asset) => ({from_address: from, to_address: W, amount: String(amount), asset, contract, tx_hash: 'i' + hash++});
  const rows = c.fcRankCounterparties([into('0xspam', 1e6, 'x9'), into('0xa', 5, 'USDT'), into('0xb', 4, 'USDT'), into('0xn', 1, 'ETH', null)], W, 'in', () => ({}));
  assert.deepEqual(rows.map(r => r.address), ['0xa', '0xn', '0xb', '0xspam']); assert.match(rows[3].why, /a token that only this address sent/);
});

test('expansion is limited, counts everything left out, and the next step continues', () => {
  const c = canvas(INFO, {filter: l => l.filter(t => t.asset !== 'OLD')});
  const d = {transfers: [...Array(8)].map((_, i) => out('0x' + i, 100 - i)).concat(out('0xbad', 1), out('0xscam', 1), out('0xold', 1, 'OLD')), spam_hidden: 4, next_cursor: 'x'};
  const n = c.FC.nodes.get('eth|' + W);
  assert.equal(c.fcApplyExpansion(n.id, d, 'out', 3).added, 3);
  let html = c.fcExpansionHtml(n, d);
  assert.match(html, /3 destinations added last, 7 left out/); assert.match(html, /Left out: 7 ranked by amount\./);
  assert.match(html, /1 more excluded by the Analyze options/); assert.match(html, /4 suspected spam or fake-token transfers hidden/);
  assert.match(html, /Older transfers are not read yet/); assert.match(html, /data-fcnext="out">Add next 3 destinations/);
  assert.ok(!html.includes('Scam <b>'), 'labels are escaped');
  c.fcApplyExpansion(n.id, d, 'out', 50);
  html = c.fcExpansionHtml(n, {...d, next_cursor: null});
  assert.match(html, /7 destinations added last, 0 left out/); assert.ok(!html.includes('data-fcnext'));
  assert.equal(c.FC.tx.size, 10);
});

test('expansion picks only addresses that pass the Show filters, adds all their transfers, and counts the rest (T07-02)', () => {
  const at = day => ({timestamp: `2026-01-${day}T10:00:00Z`});
  const d = {transfers: [out('0xbig', 900, 'USDT', at('01')), out('0xmid', 50, 'USDT', at('20')), out('0xmid', 3, 'ETH', at('02')), out('0xeth', 9, 'ETH', at('21')), out('0xscam', 1, 'USDT', at('22'))], next_cursor: null};
  const c = canvas(INFO, {show: {fcAsset: {value: 'USDT'}, fcFrom: {value: '2026-01-15'}}}), n = c.FC.nodes.get('eth|' + W);
  const plan = c.fcExpansionPlan(n, d, 'out');
  assert.deepEqual(plan.next.map(r => r.address), ['0xscam', '0xmid']); assert.equal(plan.hidden, 2); assert.equal(plan.filtered, 0);
  assert.match(plan.next[1].why, /by USDT total \(50\)/);
  assert.equal(c.fcApplyExpansion(n.id, d, 'out', 5).added, 3, 'the ETH transfer of a picked address is there when the filter is cleared');
  const html = c.fcExpansionHtml(n, d);
  assert.match(html, /No other destinations pass the Show filters\. 2 more do not pass the Show filters/); assert.ok(!html.includes('are on the canvas'));
  const risky = canvas(INFO, {show: {fcRisk: {value: 'flagged'}}});
  assert.deepEqual(risky.fcExpansionPlan(risky.FC.nodes.get('eth|' + W), d, 'out').next.map(r => r.address), ['0xscam'], 'labels of addresses not drawn yet count');
});

function filters() {
  const el = {fcNoZero: {type: 'checkbox', checked: false}, fcWrap: {clientWidth: 400, clientHeight: 300}};
  for (const id of ['fcMin', 'fcFrom', 'fcTo']) el[id] = {value: ''};
  for (const [id, options] of Object.entries({fcAsset: ['', 'USDT'], fcNetFilter: ['', 'eth'], fcRisk: ['', 'flagged'], fcHlMode: ['', 'risk']})) {
    let v = ''; el[id] = {get value() { return v; }, set value(x) { v = options.includes(x) ? x : ''; this.selectedIndex = options.indexOf(x); }, selectedIndex: 0};
  }
  const FC = {view: {k: 1, x: 0, y: 0}};
  return {el, FC, ...new Function('$', 'FC', 'fcApplyView', cut(flow, 'const FC_FILTERS', 'function fcExportObject') + '; return {fcFilterState, fcApplyFilters, fcApplySavedView};')(id => el[id], FC, () => {})};
}

test('a reopened canvas gets its own filters back, and unknown or missing ones are cleared', () => {
  const a = filters(); a.el.fcAsset.value = 'USDT'; a.el.fcMin.value = '10'; a.el.fcNoZero.checked = true; a.el.fcHlMode.value = 'risk';
  const saved = JSON.parse(JSON.stringify(a.fcFilterState())), b = filters();
  assert.deepEqual(b.fcApplyFilters(saved), ['asset', 'minimum amount', 'hide zero-value', 'highlight']);
  assert.deepEqual(b.fcFilterState(), a.fcFilterState()); assert.equal(b.FC.hlMode, 'risk');
  assert.deepEqual(b.fcApplyFilters(undefined), []); assert.equal(b.el.fcMin.value, ''); assert.equal(b.FC.hlMode, '');
  assert.deepEqual(b.fcApplyFilters({fcAsset: 'GONE', fcMin: {}, fcNoZero: 'yes'}), []);
});

test('the saved view keeps the same point in the middle on another screen size', () => {
  const c = filters();
  assert.equal(c.fcApplySavedView({k: 2, x: 100, y: 50, w: 1000, h: 600}), true);
  assert.deepEqual(c.FC.view, {k: 2, x: 400 / 2 - (500 - 100), y: 300 / 2 - (300 - 50)});
  for (const bad of [undefined, {k: 1, x: 0, y: 0}, {k: 0, x: 0, y: 0, w: 1, h: 1}, {k: '1', x: 0, y: 0, w: 1, h: 1}]) assert.equal(c.fcApplySavedView(bad), false);
});

test('replay goes from oldest to newest, counts transfers without a time, and dims only what comes later', () => {
  const id = (t, side) => 'eth|' + t[side];
  const make = new Function('fcKey', 'tFrom', 'tTo', cut(pro, 'function fcReplayList', 'const fcReducedMotion') + cut(pro, 'function fcReplayHighlight', 'function fcReplayShow') + '; return {fcReplayList, fcReplayHighlight};');
  const r = make(t => t.tx_hash, t => id(t, 'f'), t => id(t, 't'));
  const {list, untimed} = r.fcReplayList([{tx_hash: 'c', f: 'B', t: 'C', timestamp: '2026-01-02T00:00:00Z'}, {tx_hash: 'b', f: 'A', t: 'B', timestamp: '2026-01-02T01:00:00+05:00', block: 9},
    {tx_hash: 'x', f: 'A', t: 'B', timestamp: null}, {tx_hash: 'a', f: 'A', t: 'B', timestamp: '2026-01-01T20:00:00Z', block: 8}]);
  assert.deepEqual(list.map(t => t.tx_hash), ['a', 'b', 'c']); assert.equal(untimed, 1);
  const h = r.fcReplayHighlight(list, 2);
  assert.deepEqual([...h.edges], ['eth|B>eth|C']); assert.ok(h.seen.has('eth|A>eth|B') && !h.seen.has('eth|C'));
});

test('replay has step buttons and never plays by itself when less motion is asked for', () => {
  assert.match(cut(pro, 'function fcReplayToggle', 'function fcReplaySync'), /if \(!r \|\| fcReducedMotion\(\)\) return/);
  assert.doesNotMatch(cut(pro, 'function fcReplayStart', 'function fcReplayToggle'), /setInterval/);
  for (const name of ['fcReplayPrev', 'fcReplayNext', 'fcReplayPlay', 'fcReplayRange', 'fcReplayClose', 'fcGraphml', 'sfHistory']) assert.equal(page.split(`id="${name}"`).length, 2, name);
});

test('signer history shows unread blocks as unknown and escapes what a server sends', () => {
  const code = cut(read('safe.js'), 'const EVENT = {setup', 'async function signers');
  const render = new Function('e', 'addrLink', 'txLink', 'table', 'fmtTime', code + '; return signersHtml;')(escapeHtml, (n, a) => escapeHtml(a), (n, h) => escapeHtml(h),
    (h, rows) => rows.map(r => r.join('|')).join('\n'), v => v);
  const base = {network: 'ethereum', state: 'incomplete', read: {from_block: 90, to_block: 100}, unread: [{from_block: 0, to_block: 89, status: 'unknown'}], current: {owners: ['0xa'], threshold: 1},
    changes: [], changes_omitted: 0, notes: ['<img src=x>'], source: 'node', retrieved_at: 'now'};
  const empty = render(base);
  assert.match(empty, /Unknown<\/strong>: blocks 0 to 89 were not read/); assert.match(empty, /No signer change in the blocks that were read/); assert.ok(!empty.includes('<img'));
  const rows = render({...base, changes: [{block: 95, tx_hash: 'h1', timestamp: null, events: [{event: 'owner_added', owner: '0xb'}], owners_after: null, threshold_after: null}]});
  assert.match(rows, /Not read\|95\|<strong>Owner added<\/strong> 0xb\|Unknown\|h1/);
  assert.match(render({...base, read: null, state: 'unavailable'}), /The signer history is unknown/);
});
