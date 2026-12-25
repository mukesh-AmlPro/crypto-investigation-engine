// S7.23: a version without a decision is never shown as approved, missing measurements are said, and all text is text.
'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const root = path.join(__dirname, '..', '..'), read = f => fs.readFileSync(path.join(root, f), 'utf8'), BAD = '"><img src=x onerror=alert(1)>';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const ctx = {console, document: {addEventListener() {}}, escapeHtml: esc, fmtTime: t => 'T' + t, netName: n => n, table: (h, r) => `<table><tr>${h.map(x => `<th>${esc(x)}</th>`).join('')}</tr>${r.map(x => '<tr><td>' + x.join('</td><td>') + '</td></tr>').join('')}</table>`};
ctx.globalThis = ctx; vm.createContext(ctx); vm.runInContext(read('frontend/riskmodels.js'), ctx);
const {html, cardHtml, measuredHtml, decisionHtml} = ctx.riskModelsUi, measured = JSON.parse(read('backend/app/intel/risk_model_evidence.json'));
const model = (extra = {}) => ({model: 'AWRM', name: 'Wallet model', version: measured.wallet_version, method: 'Average', bands: [{from: 90, band: 'Critical'}, {from: 0, band: 'Low'}], factors: [{factor: 'sanctions', name: 'Lists', weight: 25, how: 'x'}], inputs: ['x'], minimum_rules: ['Rule one'],
  label_minimums: [{category: 'scam', minimums: {'PUBLICLY REPORTED': 60}}, {category: 'gambling', minimums: {}}], measured, known_errors: [{text: 'Known error', source: 'doc'}], limitations: ['Limit'], history: [{version: 'v', date: 'd', change: 'c'}], decision: null, ...extra});

test('without a stored decision the card says so and shows no approval', () => {
  const h = cardHtml(model(), false); assert.match(h, /No decision stored/); assert.doesNotMatch(h, /Approved|data-rm-form/); assert.match(cardHtml(model(), true), /data-rm-form="AWRM"/);
  assert.match(decisionHtml(model({decision: {status: 'approved', decided_by: 'Super Admin', decided_at: '1', note: 'n'}})), /Approved.*Super Admin/s);
  assert.match(h, /Critical from 90 · Low from 0 to under 90/); assert.match(h, /<td>scam<\/td><td>60<\/td>/); assert.match(h, /<td>gambling<\/td><td>none<\/td>/); assert.match(h, /Known error/);
});
test('measurements come with their limits; what was not measured and what belongs to another version is said', () => {
  const h = measuredHtml(model(), measured);
  assert.match(h, new RegExp(`${measured.golden.in_expected_band} of ${measured.golden.cases}</b> made-up situations`)); assert.match(h, /Not accuracy/); assert.match(h, /not real-world accuracy/); assert.match(h, /Signals for theft wallets: not measured/); assert.match(h, /not always caught/);
  assert.match(measuredHtml(model({version: 'risk-9'}), measured), /not for the running version/); assert.match(measuredHtml(model(), null), /could not be read/);
  assert.match(measuredHtml(model({model: 'ATRM', version: measured.transaction_version}), measured), /no measurement of this model against real/);
});
test('hostile text stays text, and the page can be reached from a score', () => {
  const m = model({name: BAD, version: BAD, method: BAD, bands: [{from: BAD, band: BAD}], factors: [{name: BAD, weight: BAD, how: BAD}], minimum_rules: [BAD], label_minimums: [{category: BAD, minimums: {[BAD]: BAD}}], known_errors: [{text: BAD, source: BAD}], limitations: [BAD], history: [{version: BAD, date: BAD, change: BAD}], decision: {status: BAD, decided_by: BAD, decided_at: BAD, note: BAD}});
  assert.doesNotMatch(html({note: BAD, models: [m, {...m, model: 'ATRM', findings: [{finding: BAD, check: BAD, score: BAD, band: BAD}], not_checked: BAD}], activations: [{decided_at: BAD, version: BAD, status: BAD, note: BAD, decided_by: BAD}]}, true), /<img/);
  const page = read('frontend/index.html'); assert.match(page, /id="rmCard"/); assert.ok((page.match(/data-pt-go="screen:models"/g) || []).length >= 2);
});
