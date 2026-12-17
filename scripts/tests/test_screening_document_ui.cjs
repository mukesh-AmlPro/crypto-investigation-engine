'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const escapeHtml = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function page(apiFn) {
  const els = {}, win = {}, calls = [];
  const el = id => els[id] ||= {id, value: '', textContent: '', innerHTML: '', checked: false, files: [], on: {}, boxes: [],
    addEventListener(n, f) { this.on[n] = f; }, scrollIntoView() {}, focus() { this.focused = true; },
    querySelectorAll() { return this.boxes; }};
  const ctx = {escapeHtml, netName: n => n.toUpperCase(), FormData: class { constructor() { this.d = {}; } append(k, v) { this.d[k] = v; } },
    api: (url, o) => { calls.push([url, o]); return apiFn(url, o); }, window: {addEventListener(n, f) { win[n] = f; }},
    document: {getElementById: el, addEventListener(_n, f) { f(); }}};
  vm.runInNewContext(read('screening-document.js'), ctx);
  return {el, win, calls, ux: ctx.screeningDocument, submit: () => el('sdForm').on.submit({preventDefault() {}}),
    use: () => el('sdResult').on.click({target: {closest: () => true}})};
}
const doc = over => ({addresses: [
  {address: 'a1', networks: ['ethereum', 'polygon'], occurrences: 2, locations: ['<b>!A1'], could_be_transaction_hash: false},
  {address: 'h1', networks: ['sui'], occurrences: 1, locations: ['line 2'], could_be_transaction_hash: true}],
  rejected: [], rejected_total: 0, limits: [], coverage: 'c', note: 'n', ...over});

test('escapes document text, shows limits and leaves hash-shaped values unticked', () => {
  const html = page().ux.resultHtml(doc({limits: ['Only the first 1'], rejected_total: 1,
    rejected: [{text: '<img>', location: 'line 9', reason: 'bad'}]}), n => n);
  assert.match(html, /&lt;b&gt;!A1/);
  assert.match(html, /&lt;img&gt; \(line 9\)/);
  assert.match(html, /Only the first 1/);
  assert.match(html, /data-sd="0"[^>]* checked/);
  assert.doesNotMatch(html, /data-sd="1"[^>]* checked/);
  assert.match(html, /Could be a transaction hash/);
});

test('needs the authorisation box, then fills the list without screening', async () => {
  const p = page(async () => doc());
  p.el('sdFile').files = [{size: 10}];
  await p.submit();
  assert.equal(p.calls.length, 0);
  assert.match(p.el('sdStatus').textContent, /authorised/);
  p.el('sdOk').checked = true;
  await p.submit();
  assert.equal(p.calls[0][0], '/api/v1/intel/screen/document');
  assert.equal(p.calls[0][1].body.d.authorised, 'true');
  p.el('sdResult').boxes = [{checked: true, dataset: {sd: '0'}}, {checked: false, dataset: {sd: '1'}}];
  p.use();
  assert.match(p.el('sdStatus').textContent, /Choose a network/);
  p.el('sdNet').value = 'polygon';
  p.use();
  assert.equal(p.el('scNet').value, 'polygon');
  assert.equal(p.el('scAddrs').value, 'a1');
  assert.equal(p.calls.length, 1);
  assert.match(p.el('sdStatus').textContent, /one wallet search/);
});

test('a new sign-in clears the document and ignores a reply still on its way', async () => {
  let finish;
  const p = page(() => new Promise(r => { finish = r; }));
  p.el('sdFile').files = [{size: 10}];
  p.el('sdOk').checked = true;
  const reading = p.submit();
  p.win['amlpro:networks-ready']();
  finish(doc());
  await reading;
  assert.equal(p.el('sdResult').innerHTML, '');
  assert.equal(p.el('sdOk').checked, false);
});

test('the page loads the script and its controls', () => {
  const html = read('index.html');
  for (const id of ['sdForm', 'sdFile', 'sdOk', 'sdGo', 'sdStatus', 'sdResult']) assert.ok(html.includes(`id="${id}"`), id);
  assert.match(html, /<script src="screening-document\.js" defer>/);
});

function screening(replies) {
  const els = {}, bodies = [];
  const el = id => els[id] ||= {value: '', checked: false, innerHTML: '', on: {}, options: [], classList: {add() {}, remove() {}},
    addEventListener(n, f) { this.on[n] = f; }, insertAdjacentHTML(_p, h) { this.innerHTML = h + this.innerHTML; }};
  const ctx = {URL, $: el, escapeHtml, document: {addEventListener: (_n, f) => f()}, window: {addEventListener() {}}, setInterval: () => 0,
    fmtTime: v => v, addrLink: (_n, a) => a, txLink: (_n, h) => h, table: () => '',
    api: async (_u, o) => { bodies.push(JSON.parse(o.body)); const r = replies(bodies.length); if (r instanceof Error) throw r; return r; }};
  vm.runInNewContext(read('screening.js'), ctx);
  return {el, bodies, go: () => el('scForm').on.submit({preventDefault() {}})};
}
const reply = n => ({network: 'bitcoin', counts: {'No Direct Match Found': n}, results: [], invalid: [], note: '', methodology_version: 'f'});
const list = n => Array.from({length: n}, (_, i) => 'w' + i).join('\n');

test('a long list is sent in batches of 25 and the counts are added up', async () => {
  const p = screening(() => reply(25));
  p.el('scAddrs').value = list(51) + '\nw0';
  p.el('scIndirect').checked = true;
  await p.go();
  assert.deepEqual(p.bodies.map(b => b.addresses.length), [25, 25, 1]);
  assert.ok(p.bodies.every(b => b.include_indirect === false));
  assert.match(p.el('scResult').innerHTML, /No Direct Match Found: 75/);
});

test('a stopped list keeps finished results and the addresses not screened', async () => {
  const p = screening(n => n === 2 ? new Error('Monthly limit reached') : reply(25));
  p.el('scAddrs').value = list(30);
  await p.go();
  assert.match(p.el('scResult').innerHTML, /Stopped after 25 of 30 addresses/);
  assert.match(p.el('scResult').innerHTML, /Monthly limit reached/);
  assert.match(p.el('scResult').innerHTML, /No Direct Match Found: 25/);
  assert.equal(p.el('scAddrs').value, 'w25\nw26\nw27\nw28\nw29');
});

test('a list over the limit is refused before anything is screened', async () => {
  const p = screening(() => reply(25));
  p.el('scAddrs').value = list(201);
  await p.go();
  assert.equal(p.bodies.length, 0);
  assert.match(p.el('scResult').innerHTML, /Nothing was screened/);
});
