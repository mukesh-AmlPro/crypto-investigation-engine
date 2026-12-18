'use strict';
// S7.21.06: saved screenings added to a case as evidence. All data is TEST FIXTURE data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const escapeHtml = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function host() {
  const parts = {};
  const part = key => parts[key] ||= {innerHTML: '', textContent: '', className: '', value: '', disabled: false, on: {},
    addEventListener(n, f) { this.on[n] = f; }};
  return {parts, innerHTML: '', querySelector(sel) {
    const key = sel.replace(/[[\]]/g, '');
    const p = part(key);
    if (key === 'data-scase-case') {
      // The select's value follows the first rendered option, like a browser.
      Object.defineProperty(p, 'value', {configurable: true, get() { const m = /<option value="([^"]*)"/.exec(p.innerHTML); return m ? m[1] : ''; }});
    }
    return p;
  }};
}

function load(apiFn) {
  const ctx = {escapeHtml, api: apiFn};
  vm.runInNewContext(read('screening-case.js'), ctx);
  return ctx.screeningCase;
}

test('only open cases are offered and text is escaped', () => {
  const ux = load();
  const html = ux.optionsHtml([{id: 'c1', title: '<b>Open</b>', status: 'open'}, {id: 'c2', title: 'Closed', status: 'closed'}]);
  assert.match(html, /&lt;b&gt;Open&lt;\/b&gt; · c1/);
  assert.doesNotMatch(html, /Closed/);
  assert.match(ux.optionsHtml([]), /value="">No open cases/);
  assert.match(ux.optionsHtml(undefined), /No open cases/);
});

test('adding sends only the saved screening id, kind and case, and reports the server answer', async () => {
  const calls = [];
  const ux = load(async (url, opts) => {
    calls.push([url, opts]);
    if (url.startsWith('/api/v1/cases')) return {items: [{id: 'case-1', title: 'Fixture case', status: 'open'}]};
    return {label: 'Address screening: Official Sanctions Match'};
  });
  const h = host();
  await ux.mount(h, {kind: 'address', screening_id: 'sid-1', title: 'Add <it>'});
  assert.match(h.innerHTML, /Add &lt;it&gt;/);
  const button = h.parts['data-scase-add'];
  assert.equal(button.disabled, false);
  await button.on.click();
  const [url, opts] = calls[1];
  assert.equal(url, '/api/v1/intel/screen/case-evidence');
  assert.deepEqual(JSON.parse(opts.body), {kind: 'address', screening_id: 'sid-1', case_id: 'case-1'});
  assert.match(h.parts['data-scase-msg'].textContent, /Added to case case-1 as evidence: Address screening/);
  assert.match(h.parts['data-scase-msg'].className, /success/);
});

test('a duplicate or refused attachment shows the server message as an error', async () => {
  const ux = load(async url => {
    if (url.startsWith('/api/v1/cases')) return {items: [{id: 'case-1', title: 'Fixture', status: 'open'}]};
    throw new Error("This screening is already in the case's evidence");
  });
  const h = host();
  await ux.mount(h, {kind: 'transaction', screening_id: 'sid-2'});
  await h.parts['data-scase-add'].on.click();
  assert.match(h.parts['data-scase-msg'].textContent, /already in the case/);
  assert.match(h.parts['data-scase-msg'].className, /error/);
});

test('no open case or a failed case list keeps the button disabled; bad subjects render nothing', async () => {
  const empty = host();
  await load(async () => ({items: []})).mount(empty, {kind: 'address', screening_id: 'sid'});
  assert.equal(empty.parts['data-scase-add'].disabled, true);
  const failed = host();
  await load(async () => { throw new Error('Cases unavailable'); }).mount(failed, {kind: 'address', screening_id: 'sid'});
  assert.equal(failed.parts['data-scase-add'].disabled, true);
  assert.match(failed.parts['data-scase-msg'].textContent, /Cases unavailable/);
  const bad = host();
  await load(async () => ({items: []})).mount(bad, {kind: 'wallet', screening_id: 'sid'});
  assert.equal(bad.innerHTML, '');
});

test('the queue offers Add to case only for entries that name a saved result, and the transaction view mounts it', () => {
  const queue = read('screening-queue.js'), screening = read('screening.js'), html = read('index.html');
  assert.match(queue, /x\.result_id \? ` <button[^`]*data-sq-case/);
  assert.match(queue, /kind: 'address', screening_id: x\.result_id/);
  assert.match(screening, /kind: 'transaction', screening_id: d\.saved\.id/);
  assert.ok(html.indexOf('screening-case.js') > html.indexOf('screening-queue.js'));
});
