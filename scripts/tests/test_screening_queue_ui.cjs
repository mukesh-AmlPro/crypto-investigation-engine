'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const escapeHtml = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function page(apiFn) {
  const els = {}, docEvents = {}, winEvents = {};
  const el = id => els[id] ||= {id, value: '', textContent: '', innerHTML: '', hidden: {}, on: {}, focused: false,
    classList: {toggle: (_c, v) => { els[id].isHidden = v; }}, addEventListener(n, f) { this.on[n] = f; },
    scrollIntoView() {}, focus() { this.focused = true; }, querySelector: () => null};
  const ctx = {escapeHtml, fmtTime: v => 'T:' + v, addrLink: (n, a) => `<span data-net="${escapeHtml(n)}">${escapeHtml(a)}</span>`,
    api: apiFn, location: {hash: ''}, window: {addEventListener(n, f) { winEvents[n] = f; }}, signedInUser: {id: 'u'},
    document: {getElementById: el, addEventListener(n, f) { docEvents[n] = f; }}};
  vm.runInNewContext(read('screening-queue.js'), ctx);
  return {ctx, els, el, docEvents, winEvents, ux: ctx.screeningQueue};
}
const row = over => ({network: 'bitcoin', address: 'tb1-x', status: 'High-Risk Exposure', state: 'needs_review', reasons: ['Why <b>'],
  waiting_since: 'w', result_from: 'r', last_screening_complete: true, kept_from_earlier_screening: false,
  earlier_more_serious_result: null, last_review: null, new_evidence_since_review: false, ...over});

test('rows escape text and keep unknown results as warnings, never as clean', () => {
  const {ux} = page();
  const html = ux.queueHtml([row({status: '<new>'}), row({status: 'Insufficient Data'})], 'open');
  assert.match(html, /Why &lt;b&gt;/);
  assert.match(html, /b-warn">&lt;new&gt;/);
  assert.match(html, /b-warn">Insufficient Data/);
  assert.doesNotMatch(html, /b-ok/);
});

test('a kept result, new evidence and an earlier serious result are all explained', () => {
  const {ux} = page();
  const html = ux.queueHtml([row({kept_from_earlier_screening: true, new_evidence_since_review: true,
    earlier_more_serious_result: {status: 'Official Sanctions Match', screened_at: 's'},
    last_review: {decision: 'reject', analyst_email: 'a@example.test', created_at: 'c'}})], 'open');
  assert.match(html, /Result kept from the screening on T:r/);
  assert.match(html, /New evidence since the last review/);
  assert.match(html, /Earlier result: Official Sanctions Match \(T:s\)/);
  assert.match(html, /Rejected by a@example\.test, T:c/);
});

test('empty and malformed responses do not look alike', () => {
  const {ux} = page();
  assert.match(ux.queueHtml([], 'open'), /only addresses you have screened here/);
  assert.match(ux.queueHtml(undefined, 'open'), /not valid/);
});

test('the list loads in server order, pages, and reloads after a screening or review', async () => {
  const calls = [];
  const p = page(async url => { calls.push(url); return {items: [row({address: 'first'}), row({address: 'second'})], total: 120,
    counts: {needs_review: 119, escalated: 1, reviewed: 0, no_finding: 0}, ordering: 'Order.', note: 'Note.'}; });
  p.el('sqState').value = 'open';
  p.docEvents.DOMContentLoaded();
  await p.ux.refresh();
  assert.ok(p.els.sqList.innerHTML.indexOf('first') < p.els.sqList.innerHTML.indexOf('second'));
  assert.equal(p.els.sqPrev.isHidden, true);
  assert.equal(p.els.sqNext.isHidden, false);
  assert.match(p.els.sqCounts.textContent, /119 need review · 1 escalated/);
  await p.els.sqNext.on.click();
  assert.match(calls[1], /state=open&limit=50&offset=50/);
});

test('screen again fills the form with the exposure check on and leaves the search to the analyst', async () => {
  const calls = [];
  const p = page(async url => { calls.push(url); return {items: [row({network: 'tron', address: 'TX'})], total: 1}; });
  p.el('sqState').value = 'open';
  p.docEvents.DOMContentLoaded();
  await p.ux.refresh();
  p.els.sqList.on.click({target: {closest: () => ({dataset: {sqAgain: '0'}})}});
  assert.equal(p.els.scNet.value, 'tron');
  assert.equal(p.els.scAddrs.value, 'TX');
  assert.equal(p.els.scExposure.checked, true);
  assert.equal(p.els.scGo.focused, true);
  assert.equal(calls.length, 1);
});

test('signing in as someone else clears the previous list before anything loads', async () => {
  const p = page(async () => ({items: [row({address: 'previous-user'})], total: 1}));
  p.el('sqState').value = 'open';
  p.docEvents.DOMContentLoaded();
  await p.ux.refresh();
  assert.match(p.els.sqList.innerHTML, /previous-user/);
  p.winEvents['amlpro:networks-ready']();
  assert.equal(p.els.sqList.innerHTML, '');
});

test('the page has every element the queue uses and loads it after the review form', () => {
  const html = read('index.html');
  for (const id of ['sqCard', 'sqState', 'sqRefresh', 'sqCounts', 'sqList', 'sqPrev', 'sqPage', 'sqNext', 'sqReview', 'sqNote']) {
    assert.equal(html.split(`id="${id}"`).length, 2, id);
  }
  assert.ok(html.indexOf('screening-dispositions.js') < html.indexOf('screening-queue.js'));
  assert.match(read('screening-dispositions.js'), /screeningQueue\?\.refresh\(\)/);
  assert.match(read('screening.js'), /screeningQueue\?\.refresh\(\)/);
});
