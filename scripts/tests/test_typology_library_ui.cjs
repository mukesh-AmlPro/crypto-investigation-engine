'use strict';
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/playbooks.js'), 'utf8');
const start = src.indexOf('  const TYPOLOGY_LIBRARY');
const end = src.indexOf('  function ensureModeControls', start);
assert.ok(start >= 0 && end > start, 'typology library renderer exists');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const helpers = new Function('escapeHtml', 'const e = s => escapeHtml(s);' + src.slice(start, end) + '; return {TYPOLOGY_LIBRARY,typologyHtml};')(escapeHtml);

test('typology library covers scam, ransomware workflow, layering and recipient-splitting patterns', () => {
  assert.deepEqual(helpers.TYPOLOGY_LIBRARY.map(item => item.id), [
    'rapid-movement','recipient-splitting','consolidation','peel-like-spending','dormant-activation','high-frequency',
    'repeated-counterparty','outsized-transfer','possible-layering','zero-value-transfer','address-poisoning','dust',
    'token-spoofing','lookalike-token-symbol','unsolicited-tokens','exchange-deposit','bridge-deposit','mixer-interaction',
    'repeated-transfers','repeated-payout-ratio','possible-laundering-path','threshold-clustering','circular-flow',
    'coordinated-wallets','correlated-alerts','scam-network','ransomware','trace-stops']);
  for (const item of helpers.TYPOLOGY_LIBRARY) {
    assert.match(item.example, /synthetic \/ illustrative only/i);
    assert.ok(item.rule.length > 20);
    assert.ok(item.limitations.length >= 3);
    assert.ok(item.sourceUrl.startsWith('https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/'));
  }
  assert.match(helpers.TYPOLOGY_LIBRARY.find(x => x.id === 'ransomware').scope, /no dedicated ransomware detector/i);
  assert.match(helpers.TYPOLOGY_LIBRARY.find(x => x.id === 'recipient-splitting').scope, /not a legal or regulatory structuring classification/i);
});

test('published thresholds stay tied to the backend behaviour and scam methodology sources', () => {
  const behaviour = readFileSync(join(__dirname, '../../backend/app/intel/behaviour.py'), 'utf8');
  const scam = readFileSync(join(__dirname, '../../docs/SCAM_NETWORK.md'), 'utf8');
  const layering = helpers.TYPOLOGY_LIBRARY.find(x => x.id === 'possible-layering').rule;
  const splitting = helpers.TYPOLOGY_LIBRARY.find(x => x.id === 'recipient-splitting').rule;
  const scamRule = helpers.TYPOLOGY_LIBRARY.find(x => x.id === 'scam-network').rule;
  assert.ok(behaviour.includes('Incoming transfer followed by an outgoing transfer of >=90% of the same asset within 60 minutes; triggered at >=2 occurrences.'));
  assert.ok(behaviour.includes('A transaction with >=5 distinct recipients, or >=5 distinct recipients within 60 minutes after an incoming transfer.'));
  assert.ok(behaviour.includes('Both rapid movement and splitting indicators triggered in the same sample.'));
  assert.match(layering, /90%.*60 minutes/i);
  assert.match(layering, /both rapid_movement and splitting/i);
  assert.match(splitting, /five distinct recipients/i);
  assert.ok(scam.includes('two or more victims'));
  assert.match(scamRule, /two or more victims/i);
  assert.match(scamRule, /Medium only/i);
  const playbooks = readFileSync(join(__dirname, '../../backend/app/intel/playbooks.py'), 'utf8');
  const ransomRule = helpers.TYPOLOGY_LIBRARY.find(x => x.id === 'ransomware').rule;
  assert.match(playbooks, /"id": "ransomware"[^}]*Trace forward from the payment \(2–4 hops\)[^}]*screening result with dataset version/);
  assert.match(ransomRule, /2–4 hops.*screening result with dataset version/);
});

test('typology detail exposes rules, illustrative example, limitations and source safely', () => {
  const item = helpers.TYPOLOGY_LIBRARY.find(x => x.id === 'possible-layering');
  const html = helpers.typologyHtml(item);
  assert.match(html, /Rule or workflow/);
  assert.match(html, /Synthetic \/ illustrative only/i);
  assert.match(html, /Known limitations/);
  assert.match(html, /Method and source/);
  assert.match(html, /do not establish identity, ownership, intent or guilt/i);
  const hostile = helpers.typologyHtml({...item,title:'<img src=x onerror=alert(1)>',sourceUrl:'javascript:alert(1)',sourceLabel:'<script>bad</script>'});
  assert.ok(!hostile.includes('<img'));
  assert.ok(!hostile.includes('<script>'));
  assert.ok(!hostile.includes('href="javascript:'));
});

test('typology and workflow mode controls are accessible and do not add typologies to cases', () => {
  assert.match(src, /aria-pressed/);
  assert.match(src, /Typology library/);
  assert.ok(src.includes(" $('pbCaseRow').classList.add('hidden')") || src.includes("$('pbCaseRow').classList.add('hidden')"));
  assert.match(src, /No live wallet is analysed here/);
});

function workflowFixture() {
  const pending = [], messages = [], fields = {};
  const $ = id => fields[id] ||= {
    classList:{add() {}, remove() {}}, setAttribute(k, v) { this[k] = v; }, getAttribute(k) { return this[k]; }
  };
  const context = { $, escapeHtml, document:{addEventListener() {}},
    api: path => new Promise((resolve, reject) => pending.push({path, resolve, reject})),
    msg: (_, text) => messages.push(text) };
  require('node:vm').runInNewContext(src.replace('globalThis.playbooksUx = {', 'globalThis.playbooksUx = {setMode, show, addToCase,'), context);
  return { $, pending, messages, ...context.playbooksUx };
}

test('typology mode rejects delayed workflow lists, details and errors', async () => {
  const { $, pending, setMode, show } = workflowFixture();
  setMode('playbooks');
  const stale = show('old');
  setMode('typologies');
  const list = $('pbList').innerHTML, detail = $('pbDetail').innerHTML;
  pending[0].resolve({items:[]});
  pending[1].reject(new Error('stale request'));
  await stale;
  assert.equal($('pbList').innerHTML, list);
  assert.equal($('pbDetail').innerHTML, detail);
  assert.equal($('pbAdd').disabled, true);
});

test('workflow submissions bind to one case and cannot repeat while pending', async () => {
  const { $, pending, messages, show, addToCase } = workflowFixture();
  const showing = show('review');
  pending[0].resolve({id:'review',title:'Review',required_information:[],workflow:[],relevant_tools:[],
    evidence_checklist:[],known_limitations:[],findings_template:[]});
  await new Promise(resolve => setImmediate(resolve));
  pending[1].resolve({items:[{id:'first',title:'First'},{id:'other',title:'Other'}]});
  await showing;
  $('pbCase').value = 'first';
  const saved = addToCase();
  $('pbCase').value = 'other';
  await addToCase();
  assert.equal(pending.length, 3);
  assert.match(pending[2].path, /cases\/first$/);
  pending[2].resolve({});
  await saved;
  assert.match(messages[0], /case first /);
  assert.equal($('pbAdd').disabled, false);
});

test('each detail pairs its example with an escaped, rule-specific counterexample', () => {
  const boundaries = {
    'scam-network': /second victim wallet/,
    ransomware: /different recipient from the ransom note/,
    'possible-layering': /no qualifying split/,
    'recipient-splitting': /only four distinct addresses/
  };
  for (const item of helpers.TYPOLOGY_LIBRARY) {
    const html = helpers.typologyHtml(item);
    assert.ok(item.counterexample.length > 20);
    if (boundaries[item.id]) assert.match(item.counterexample, boundaries[item.id]);
    assert.ok(html.includes(escapeHtml(item.rule)));
    for (const limit of item.limitations) assert.ok(html.includes(escapeHtml(limit)));
    assert.ok(html.includes(escapeHtml(item.example)));
    assert.ok(html.includes(escapeHtml(item.counterexample)));
    assert.equal(html.split('Counterexample (illustrative)').length, 2);
    const injected = helpers.typologyHtml({...item, counterexample: '<script>bad</script>'});
    assert.ok(injected.includes('&lt;script&gt;bad&lt;/script&gt;'));
    assert.ok(!injected.includes('<script>'));
  }
});

const TEXT_FIELDS = ['title','scope','looksLike','rule','example','counterexample','appears','methodology'];
const LIST_FIELDS = ['ordinary','limitations','nextChecks'];

test('every entry renders every field, marks its example as invented and claims no proof', () => {
  for (const item of helpers.TYPOLOGY_LIBRARY) {
    const html = helpers.typologyHtml(item);
    for (const field of TEXT_FIELDS) assert.ok(item[field] && html.includes(escapeHtml(item[field])), item.id + ' ' + field);
    for (const field of LIST_FIELDS) {
      assert.ok(item[field].length, item.id + ' ' + field);
      for (const line of item[field]) assert.ok(html.includes('<li>' + escapeHtml(line) + '</li>'), item.id + ' ' + field);
    }
    assert.match(item.example, /^Invented example/);
    assert.match(html, /data-typology-back/);
  }
});

test('hostile text in any field is escaped in the entry and the list', () => {
  const bad = '"><img src=x onerror=alert(1)>';
  const item = {...helpers.TYPOLOGY_LIBRARY[0], id: bad, sourceUrl: bad, sourceLabel: bad};
  for (const field of TEXT_FIELDS) item[field] = bad;
  for (const field of LIST_FIELDS) item[field] = [bad];
  assert.ok(!helpers.typologyHtml(item).includes('<img'));
});

test('opening an entry moves focus to it and back returns focus to its button', () => {
  const { $, typologyListHtml, openTypology, backToList, TYPOLOGY_LIBRARY, setMode } = workflowFixture();
  const focused = [];
  const buttons = TYPOLOGY_LIBRARY.map(item => ({dataset: {typology: item.id}, attrs: {}, focus() { focused.push(item.id); },
    setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; }}));
  $('pbList').querySelectorAll = () => buttons;
  $('pbTypologyTitle').focus = () => focused.push('title');
  setMode('typologies');
  assert.equal($('pbList').innerHTML, typologyListHtml());
  assert.equal(typologyListHtml().split('<button').length - 1, TYPOLOGY_LIBRARY.length);
  assert.match(typologyListHtml(), /white-space:normal/);
  openTypology('dust');
  assert.match($('pbDetail').innerHTML, /id="pbTypologyTitle" tabindex="-1"/);
  assert.equal(buttons.filter(b => b.attrs['aria-current']).map(b => b.dataset.typology).join(), 'dust');
  backToList('dust');
  assert.deepEqual(focused, ['title', 'dust']);
});
