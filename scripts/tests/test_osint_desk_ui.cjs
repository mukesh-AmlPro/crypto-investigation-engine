// S12.21.08: the relationship graph draws only transfers from the answer, a lookup becomes evidence with its source and gaps, and changes of watched domains are shown.
'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const root = path.join(__dirname, '..', '..', 'frontend'), read = f => fs.readFileSync(path.join(root, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';'), BAD = '"><img src=x onerror=alert(1)>';
function load(file, extra = {}) {
  const els = {}, ctx = {console, els, document: {addEventListener() {}, getElementById: id => (els[id] ||= {innerHTML: ''})}, $: id => (els[id] ||= {innerHTML: ''}), escapeHtml: esc, short: a => String(a), fmtTime: t => 'T' + t,
    addrLink: (n, a) => `<button data-investigate="${esc(a)}">${esc(a)}</button>`, txLink: (n, h) => `<button data-tx="${esc(h)}">${esc(h)}</button>`, table: (h, r) => r.map(x => x.join('|')).join('\n'), ...extra};
  ctx.globalThis = ctx; ctx.window = ctx; vm.createContext(ctx); vm.runInContext(read(file), ctx); return ctx;
}
const edge = (from, to, tx) => ({from, to, tx_hash: tx, asset: 'BTC', amount: '1', timestamp: '1', victims: ['v1']});
const dest = (address, extra = {}) => ({address, victims_reaching: 2, victims: ['v1', 'v2'], position_in_flow: 'p', hops: [1], labels: [], flagged: false, evidence: {}, confidence: 'Low', confidence_basis: 'basis', alternative_explanations: [], ...extra});
const answer = (extra = {}) => ({network: 'bitcoin', summary: 's', common_destinations: [dest('s1')], profit_sharing: [], per_victim: {}, data_gaps: [], disclaimer: 'd', methodology_version: 'm',
  infrastructure_graph: {nodes: [{address: 'v1', role: 'victim'}, {address: 'v2', role: 'victim'}, {address: 's1', role: 'common_destination'}], edges: [edge('v1', 's1', 'h1'), edge('v1', 's1', 'h2'), edge('v2', 's1', 'h3')]}, ...extra});

test('the graph holds the transfers of the answer, one line for each pair of wallets, and payouts apart', () => {
  const ui = load('scamnetwork.js').scamNetworkUi, d = answer({profit_sharing: [{address: 's1', splits: ['80/20'], recipients: {r1: 3}, supporting_transactions: [], confidence: 'Low'}, {address: 'unknown', recipients: {r9: 1}}]}), g = ui.graphModel(d);
  assert.deepEqual(JSON.parse(JSON.stringify(g.edges.map(x => [x.from, x.to, x.kind, x.times]))), [['v1', 's1', 'seen', 2], ['v2', 's1', 'seen', 1], ['s1', 'r1', 'payout', 3]]);
  const html = ui.graphHtml(d, 's1');
  assert.equal((html.match(/class="sn-edge seen/g) || []).length, 2); assert.equal((html.match(/class="sn-edge payout/g) || []).length, 1); assert.match(html, /a pattern and not proof/); assert.match(html, /role="button" tabindex="0" data-sn-node="s1" aria-pressed="true"/);
  assert.match(html, /Received from/); assert.match(html, /data-tx="h1"/); assert.match(html, /No label is known/); assert.match(ui.pickHtml(d, ''), /Select a wallet/);
  assert.equal(ui.graphHtml(answer({infrastructure_graph: {nodes: [], edges: []}}), ''), '');
});
test('a long column is cut and says so, and hostile text stays text', () => {
  const ui = load('scamnetwork.js').scamNetworkUi, nodes = Array.from({length: 15}, (_, i) => ({address: 'v' + i, role: 'victim'})).concat({address: BAD, role: 'common_destination'});
  const html = ui.graphHtml(answer({common_destinations: [dest(BAD, {confidence_basis: BAD, labels: [{label: BAD}]})], infrastructure_graph: {nodes, edges: [edge('v0', BAD, BAD)]}}), BAD);
  assert.match(html, /3 more wallet\(s\) are not drawn/); assert.doesNotMatch(html, /<img/);
});
test('payouts that could not be read are not shown as "none found"', () => {
  const ctx = load('scamnetwork.js'), show = d => { ctx.scamNetworkUi.render(d); return ctx.els.snResult.innerHTML; };
  const h = show(answer({profit_sharing: [{address: 's1', error: 'down'}]}));
  assert.match(h, /payouts of .*could not be read, so nothing is known/); assert.doesNotMatch(h, /No repeated payout splits/); assert.match(show(answer()), /No repeated payout splits/); assert.doesNotMatch(show(answer()), /b-ok/);
});
test('a lookup becomes evidence with its facts, sources, time and what was not answered', () => {
  const {evidence} = load('osintevidence.js').osintEvidence, ok = (source, data) => ({status: 'ok', source, retrieved_at: '2026-01-02T00:00:00Z', data});
  const x = evidence('domain', {domain: 'a.example', retrieved_at: '2026-01-02T00:00:00Z', flags: ['new domain'], note: 'n', rdap: ok('RDAP', {registrar: 'R', created: '2025-12-01T00:00:00Z', nameservers: ['ns1']}), dns: ok('DNS', {A: ['192.0.2.1'], AAAA: []}), certificates: {status: 'unavailable', source: 'CT', data: null}});
  assert.equal(x.evidence_type, 'osint domain'); assert.equal(x.reference, 'a.example'); assert.match(x.description, /Registrar: R\nRegistered: 2025-12-01\nName servers: ns1\nA records: 192\.0\.2\.1\nAutomatic flag: new domain/); assert.equal(x.source, 'RDAP; DNS'); assert.equal(x.captured_at, '2026-01-02T00:00:00Z');
  assert.match(x.limitations, /Not answered or switched off: certificates\. This says nothing about the website/);
  const none = evidence('ip', {ip: '192.0.2.1', rdap: {status: 'unavailable', source: 'RDAP', data: null}});
  assert.equal(none.description, 'No facts were returned.'); assert.equal(none.source, 'No source answered'); assert.match(none.limitations, /registration/);
  const wallet = evidence('wallet', {address: 'w', threatfox: ok('ThreatFox', [{malware: 'M', threat_type: 't', first_seen: '2026'}])});
  assert.match(wallet.description, /ThreatFox indicator: M, t, first seen 2026/); assert.ok(evidence('domain', {domain: 'x'.repeat(400), flags: ['y'.repeat(9000)]}).description.length <= 5000);
});
test('only public-source evidence of the case is listed, as text', () => {
  const {tableHtml, optionsHtml, offer} = load('osintevidence.js').osintEvidence;
  const h = tableHtml({evidence: [{evidence_type: 'osint domain', label: BAD, reference: BAD, source: '', description: BAD, limitations: BAD, created_by: BAD, created_at: '1'}, {evidence_type: 'tx hash', label: 'other'}]});
  assert.doesNotMatch(h, /<img|other/); assert.match(h, /not stated/); assert.match(h, /unverified/); assert.match(tableHtml({evidence: []}), /No website or other public-source evidence/); assert.doesNotMatch(optionsHtml([{id: BAD, title: BAD}], '', 'x'), /<img/);
  offer('domain', {domain: 'a.example'});
});
test('the result stands directly below the form, and both pages are joined by tabs', () => {
  const html = read('index.html'), page = html.slice(html.indexOf('data-page="osint"')).split('<section class="page"')[0], tabs = read('pagetabs.js');
  assert.ok(page.indexOf('id="osForm"') < page.indexOf('data-form-result') && page.indexOf('data-form-result') < page.indexOf('id="osOffer"')); assert.match(page, /id="osActions"/); assert.match(page, /id="osEvidenceCard"/);
  assert.match(tabs, /victims: \['Several victims', \[\], \['scam', 'victims'\]\]/); assert.match(tabs, /evidence: \['Case evidence', \[\], \['osint', 'evidence'\]\]/); assert.match(read('osint.js'), /osintEvidence\?\.offer\(kind, r\)/);
});
