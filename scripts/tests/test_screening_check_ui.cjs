'use strict';
// S7.21.14: the score, the percentages and the download on the screening page. All data is TEST FIXTURE data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const SID = '0123abcd-0000-4000-8000-000000000001';

function load(extra = {}) {
  const ctx = {escapeHtml: s => String(s), ...extra};
  vm.createContext(ctx);
  for (const f of ['riskviz.js', 'screening-report.js', 'screening-check.js']) vm.runInContext(read(f), ctx);
  return ctx;
}

const row = (category, level, share, usd, entities = []) => ({category, title: category, level, share_pct: share, usd, transfers: 2, transactions: ['ab'.repeat(32)], entities});
function check(change = {}) {
  return {score: 82, band: 'High', headline: 'Dealt with: Mixer.', score_method: 'risk-x', disclaimer: 'Triage only.', firmness: null, minimum_rules: ['A rule.'], purpose: 'general', purpose_title: 'General check', previous: null,
    factors: [{factor: 'exposure', points: 12, explanation: '<b>one</b>'}], score_parts: [{factor: 'exposure', weight: 20, score: 60, contribution: 12, available: true}, {factor: 'sanctions', weight: 25, score: null, contribution: null, available: false}],
    entity: {known: true, name: '<img src=x>', category: 'Exchange', source: 'List', classification: 'PUBLICLY REPORTED', contract_type: null, warnings: []}, sanctions: {classification: 'No match found', matches: []},
    exposure: {basis: 'value', transfers: 3, identified_pct: 40, risky_pct: {all: 18, incoming: 30, outgoing: null}, all: [row('mixer', 'high', 18, 1800), row('unknown', 'unknown', 60, 6000), row('exchange', 'service', 0, 0.28, [{name: 'Shop'}])], incoming: [row('mixer', 'high', 30, 1800)], outgoing: [],
      basis_note: 'Shares of the value.', note: 'No label is not clean.'},
    findings: [{level: 'high', title: 'Dealt with: Mixer', text: '2 transfers.'}], actions: ['Ask for documents.'], checked: [{name: 'Sanctions list', done: true, detail: 'OFAC.'}, {name: 'Two steps away', done: false, detail: 'Not asked for.'}],
    safety: {freeze: {state: 'not_frozen', text: '', coins: 'USDT'}, fake_tokens: [{asset: 'USDT', text: 'Not listed.', contract: 'T<c>'}], fake_token_count: 1, lookalikes: [], lookalike_count: 0, network_note: null, left_out: 0},
    balance: {read: true, amount: '5', asset: 'TRX', total_usd: 1.5}, sample: {read: true, transactions: 3, from: '2026-01-01T10:00:00', to: '2026-02-01T10:00:00', complete: false}, ...change};
}

test('the result shows the score, both directions, the name, the freeze and every part with its share', () => {
  const html = load().screeningCheck.html({address: 'T1', screening_id: SID, check: check()});
  assert.match(html, /aria-label="Risk score 82 of 100, High"/);
  assert.match(html, /18%<\/b> of the value · in 30% · out —/);
  assert.match(html, /40%<\/b> of the value/);
  assert.match(html, /Not frozen now<\/b> · USDT/);
  assert.match(html, /2026-01-01 10:00 UTC to 2026-02-01 10:00 UTC \(newest only\)/);
  assert.match(html, /under 0\.01%/);                                           // 28 cents of thousands is not "0%"
  assert.match(html, /Copies of known tokens \(1\)/);
  assert.match(html, /they do not say that the same share of a new payment is risky/);
  assert.ok(!html.includes('<img') && !html.includes('<b>one</b>') && !html.includes('T<c>'));
});

test('without a score the ring has no value and no colour of a good result', () => {
  const ui = load().screeningCheck, c = check({score: null, band: 'Insufficient data', headline: 'Too little is known.'});
  assert.match(ui.ring(c), /sck-none/);
  assert.match(ui.ring(c), /No risk score: too little is known/);
  assert.doesNotMatch(ui.ring(c), /sck-part/);
  assert.match(ui.chip(c), /No score/);
  assert.equal(ui.chip(null), '');
  assert.equal(ui.html({address: 'x'}), '');
});

test('nothing measured is not shown as zero percent', () => {
  const c = check();
  c.exposure = {...c.exposure, transfers: 0, identified_pct: null, risky_pct: {all: null, incoming: null, outgoing: null}, all: [], incoming: [], basis_note: 'No transfer with another address was read.'};
  const html = load().screeningCheck.html({address: 'x', screening_id: SID, check: c});
  assert.doesNotMatch(html, /Risky exposure|Counterparties known|<h3>Exposure/);
  assert.match(html, /No transfer with another address was read/);
});

test('a transaction shows its parties and a failed one moved nothing', () => {
  const html = load({addrLink: (n, a) => `[${n}:${a}]`}).screeningCheck.transaction({...check(), transaction: {executed: false, time: null, fee: null}, total_usd: null, party_count: 1, parties: [{address: 'A', roles: ['sender'], name: null, category: 'Mixer', level: 'high', sanctions: 'No match found'}],
    transfers: [{from: 'A', to: null, asset: 'BTC', amount: null, usd: null}]}, SID, 'bitcoin');
  assert.match(html, /Failed: nothing moved/);
  assert.match(html, /\[bitcoin:A\]/);
  assert.match(html, /unknown BTC/);
  assert.match(html, /data-kind="transaction"/);
});

test('the buttons fetch the saved report and show the answer of the server', async () => {
  const calls = [], say = {textContent: ''};
  let fail = false;
  const ctx = load({downloadGet: async (url, name) => { calls.push([url, name]); if (fail) throw new Error('Downloads are part of the Pro plan.'); }});
  const button = {dataset: {sck: 'pdf', kind: 'deposit', id: SID}, disabled: false, parentElement: {querySelector: () => say}};
  await ctx.screeningCheck.save(button);
  assert.deepEqual(calls[0], [`/api/v1/intel/screen/report/deposit/${SID}?format=pdf`, 'amlpro-kyt-deposit-0123abcd.pdf']);
  assert.match(say.textContent, /audit log/);
  fail = true;
  await ctx.screeningCheck.save(button);
  assert.match(say.textContent, /Pro plan/);
  assert.equal(button.disabled, false);
  await ctx.screeningCheck.save({...button, dataset: {...button.dataset, id: '../x'}});
  assert.equal(calls.length, 2);
  assert.match(ctx.screeningCheck.html({address: 'x', check: check()}), /could not be saved, so there is no report/);
});
