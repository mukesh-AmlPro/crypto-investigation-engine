'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../frontend/monitoring.js'), 'utf8');

test('a linked alert opens its case through the existing authorized case loader', async () => {
  const nodes = new Map(), opened = [], calls = [];
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {value: '', innerHTML: '', classList: {
      add(value) { assert.equal(value, 'hidden'); }
    }, addEventListener(type, cb) { this[type] = cb; }});
    return nodes.get(id);
  };
  const location = {hash: '#watchlist'};
  let onPage;
  vm.runInNewContext(script, {
    $: node, escapeHtml: String, fmtTime: String, addrLink: String, txLink: String,
    table: (_, rows) => rows.flat().join(' '), URLSearchParams, location,
    signedInUser: {email: 'fixture@example.test'}, openCase: id => opened.push(id),
    api: async url => {
      calls.push(url);
      return url.includes('/alerts?') ? {items: [
        {id: 'linked', case_id: 'case-1', title: 'Linked', status: 'acknowledged'},
        {id: 'unlinked', title: 'New', status: 'open'}
      ]} : {};
    },
    document: {addEventListener(_, cb) { cb(); }},
    window: {addEventListener(_, cb) { onPage = cb; }}, setInterval() {}
  });
  onPage();
  await new Promise(resolve => setImmediate(resolve));
  assert.match(node('alTable').innerHTML, /data-open-alert-case="case-1">Open case/);
  assert.match(node('alTable').innerHTML, /data-al="unlinked" data-act="case">Create case/);
  assert.doesNotMatch(node('alTable').innerHTML, /data-al="linked" data-act="case"/);
  const before = calls.length;
  node('alTable').click({target: {closest: selector =>
    selector === '[data-open-alert-case]' ? {dataset: {openAlertCase: 'case-1'}} : null}});
  assert.equal(location.hash, '#cases');
  assert.deepEqual(opened, ['case-1']);
  assert.equal(calls.length, before);
});

test('flagged-funds alerts explain why and show the path (S6.6)', async () => {
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {value: '', innerHTML: '', classList: {add() {}}, addEventListener(type, cb) { this[type] = cb; }});
    return nodes.get(id);
  };
  let onPage;
  vm.runInNewContext(script, {
    $: node, escapeHtml: s => String(s).replace(/</g, '&lt;'), fmtTime: String, addrLink: (n, a) => `[${a}]`, txLink: String,
    table: (_, rows) => rows.flat().join(' '), URLSearchParams, location: {hash: '#watchlist'},
    signedInUser: {email: 'fixture@example.test'}, openCase() {},
    api: async url => url.includes('/alerts?') ? {items: [
      {id: 'a1', alert_type: 'flagged_inflow', network: 'bitcoin', title: 'Incoming funds from a flagged address', status: 'open',
       details: {flagged: [{source: 'Organisation blacklist', reason: '<b>Hacker</b>'}], hops: 1}},
      {id: 'a2', alert_type: 'flagged_inflow_indirect', network: 'bitcoin', title: 'Indirect', status: 'open',
       details: {counterparty: 'mule', hops: 2, exposure: {flagged_source: 'hacker', note: 'does not prove',
         reasons: [{source: 'Open case', reason: 'Subject of open case: X', case_id: 'c1'}]}}}
    ]} : {},
    document: {addEventListener(_, cb) { cb(); }}, window: {addEventListener(_, cb) { onPage = cb; }}, setInterval() {}
  });
  onPage();
  await new Promise(resolve => setImmediate(resolve));
  const html = node('alTable').innerHTML;
  assert.match(html, /Sender is flagged — Organisation blacklist: &lt;b>Hacker/);
  assert.match(html, /Path: \[hacker\] → \[mule\] → watched address/);
  assert.match(html, /\(case c1\)/);
  assert.match(html, /does not prove/);
});

test('monitor status reports event-trigger fallback without calling it real-time', async () => {
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {value: '', textContent: '', innerHTML: '', classList: {add() {}},
      addEventListener(type, cb) { this[type] = cb; }});
    return nodes.get(id);
  };
  let onPage;
  const status = {background_job: true, interval_minutes: 15, last_run_at: null, coverage: 'Polling coverage.',
    real_time: false, event_subscriptions: {
      'bnb-smart-chain': {enabled: true, network: 'bnb-smart-chain', status: 'active'},
      ethereum: {enabled: true, network: 'ethereum', status: 'polling_fallback'}
    }};
  vm.runInNewContext(script, {
    $: node, escapeHtml: String, fmtTime: String, addrLink: String, txLink: String,
    table: (_, rows) => rows.flat().join(' '), URLSearchParams, location: {hash: '#watchlist'},
    signedInUser: {email: 'fixture@example.test'}, openCase() {},
    api: async url => url.includes('/monitoring/status') ? status : {items: []},
    document: {addEventListener(_, cb) { cb(); }},
    window: {addEventListener(_, cb) { onPage = cb; }}, setInterval() {}
  });
  onPage();
  await new Promise(resolve => setImmediate(resolve));
  const text = node('monStatus').textContent;
  assert.match(text, /bnb-smart-chain: active/);
  assert.match(text, /ethereum: polling_fallback/);
  assert.match(text, /not real-time/);
});
