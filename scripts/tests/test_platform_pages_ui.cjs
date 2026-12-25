// S12.21.09: long tables can be filtered and are shown in portions with their full number, and the Overview draws only a graph that was saved.
'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const root = path.join(__dirname, '..', '..', 'frontend'), read = f => fs.readFileSync(path.join(root, f), 'utf8'), BAD = '"><img src=x onerror=alert(1)>';
function load(file, extra = {}) {
  const ctx = {console, document: {addEventListener() {}}, short: a => String(a), fmtTime: t => 'T' + t, netName: n => n, ...extra};
  ctx.globalThis = ctx; vm.createContext(ctx); vm.runInContext(read(file), ctx); return ctx;
}
const plain = v => JSON.parse(JSON.stringify(v));

test('the filter of a long list needs every word and every choice, and the line names all rows', () => {
  const {matching, statusText, LISTS} = load('longlists.js').longLists, rows = [{text: 'Ethereum EVM LIVE', cells: {Family: 'EVM'}}, {text: 'Bitcoin UTXO LIVE', cells: {Family: 'UTXO'}}, {text: 'Polygon EVM OFFLINE', cells: {Family: 'EVM'}}];
  assert.deepEqual(plain(matching(rows, {})), [0, 1, 2]); assert.deepEqual(plain(matching(rows, {text: 'evm live'})), [0]); assert.deepEqual(plain(matching(rows, {picks: {Family: 'EVM'}})), [0, 2]); assert.deepEqual(plain(matching(rows, {text: 'live', picks: {Family: 'UTXO'}})), [1]); assert.deepEqual(plain(matching(rows, {text: 'solana'})), []);
  assert.equal(statusText(12, 40, 40), '12 of 40 rows'); assert.equal(statusText(2, 2, 40), '2 of 2 matching rows, 40 in all');
  const html = read('index.html') + fs.readdirSync(root).filter(f => f.endsWith('.js') && f !== 'longlists.js').map(read).join('');
  for (const id of Object.keys(LISTS)) assert.ok(html.includes(`id="${id}"`), id);
  assert.doesNotMatch(read('longlists.js'), /innerHTML/);   // the text of a row is never written as code
});
const node = (a, extra = {}) => ({id: 'bitcoin|' + a, network: 'bitcoin', address: a, labels: [], ...extra}), move = (a, b) => ({from: a, to: b, tx_hash: 'h'});
test('a saved canvas and a saved trace are drawn from the start wallet, with what they hold', () => {
  const {model, flowHtml} = load('platformviz.js').platformViz, canvas = {kind: 'canvas', network: 'bitcoin', seed: 'bitcoin|w', nodes: [node('s'), node('w'), node('x', {labels: [{label: 'Bad', category: 'scam'}]})], transfers: [move('s', 'w'), move('w', 'x'), move('w', 'x'), move('w', 'gone')]};
  const m = model(canvas); assert.deepEqual(plain([...m.step]), [['bitcoin|w', 0], ['bitcoin|s', -1], ['bitcoin|x', 1]]); assert.equal(m.edges.length, 2); assert.equal(m.edges[1].times, 2);
  const html = flowHtml(canvas); assert.match(html, /aria-label="Start wallet w"/); assert.match(html, /class="sn-node ov bad"/); assert.match(html, /3 wallet\(s\), 4 transfer\(s\)/); assert.match(html, /without a label is not a safe wallet/);
  assert.match(flowHtml({network: 'bitcoin', nodes: [{address: 'a'}, {address: 'b', role: 'seed'}], edges: [move('b', 'a')]}), /Start wallet b/);
  assert.equal(flowHtml({nodes: []}), ''); assert.equal(flowHtml(undefined), '');
});
test('what does not fit is said, and text of a saved graph stays text', () => {
  const {flowHtml} = load('platformviz.js').platformViz, many = Array.from({length: 9}, (_, i) => node('n' + i));
  assert.match(flowHtml({network: 'bitcoin', seed: 'bitcoin|w', nodes: [node('w'), ...many, node('alone')], transfers: many.map(n => move('w', n.address))}), /6 wallet\(s\) are not drawn here/);
  assert.doesNotMatch(flowHtml({network: BAD, seed: BAD, nodes: [{id: BAD, address: BAD, network: BAD, labels: [{label: BAD, category: BAD}]}], transfers: []}), /<img/);
});
test('no graph, no saved item and a failed request are three different answers', async () => {
  const run = answers => load('platformviz.js', {api: async u => { const k = Object.keys(answers).filter(p => u.startsWith(p)).sort((a, b) => b.length - a.length)[0]; if (answers[k] === undefined) throw new Error('x'); return answers[k]; }}).platformViz.latest(), L = '/api/v1/workspace/investigations';
  assert.match(await run({}), /message error.*could not be loaded, so no graph is shown/); assert.match(await run({[L]: {items: []}}), /No saved graph yet/);
  assert.match(await run({[L]: {items: [{id: 'i1'}]}, [L + '/i1']: {title: 'x', graph: {}}}), /hold no graph/);
  const h = await run({[L]: {items: [{id: 'i1'}]}, [L + '/i1']: {title: BAD, network: 'bitcoin', updated_at: '1', graph: {kind: 'canvas', seed: 'bitcoin|w', nodes: [node('w')], transfers: []}}}); assert.match(h, /<svg/); assert.doesNotMatch(h, /<img/);
});
test('the search comes first on the Overview, and long parts stand in their own tabs', () => {
  const html = read('index.html'), tabs = read('pagetabs.js');
  assert.ok(html.indexOf('class="card ov-hero" data-form-result') > 0); assert.ok(html.indexOf('src="platformviz.js"') < html.indexOf('src="dashboards.js"') && html.indexOf('src="platformviz.js"') > 0);
  for (const id of ['ccLimits', 'ccRegister', 'ccRules']) { assert.match(html, new RegExp(`id="${id}"`)); assert.match(read('controlcentre.js'), new RegExp(`\\$\\('${id}'\\)\\.innerHTML`)); }
  assert.match(tabs, /limits: \['Limits and capacity'/); assert.match(read('intelreview.js'), /getElementById\('lbQueueCard'\)/);
  const src = read('intel.js'), sourcesHtml = new Function('esc', src.slice(src.indexOf('const sourcesHtml'), src.indexOf('function renderNetworkCentre')) + 'return sourcesHtml;')(s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;'));
  assert.equal(sourcesHtml([]), ''); assert.doesNotMatch(sourcesHtml([{url: 'https://a.test', name: 'A'}]), /<details/); assert.match(sourcesHtml([1, 2, 3].map(i => ({url: 'https://a.test/' + i, name: 'S' + i}))), /<summary>3 sources<\/summary>.*S1.*S3/); assert.doesNotMatch(sourcesHtml([{url: 'javascript:alert(1)', name: 'x'}]), /javascript/);
});
