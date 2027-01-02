'use strict';
// S7.21.07: download a saved screening as a KYT report. All data is TEST FIXTURE data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const SID = '0123abcd-0000-4000-8000-000000000001';

function host() {
  const parts = {};
  return {parts, innerHTML: '', querySelector(sel) {
    const key = sel.replace(/[[\]"]/g, '');
    return parts[key] ||= {textContent: '', className: '', disabled: false, on: {}, addEventListener(n, f) { this.on[n] = f; }};
  }};
}

function load(downloadGet) {
  const ctx = {downloadGet};
  vm.runInNewContext(read('screening-report.js'), ctx);
  return ctx.screeningReport;
}

test('report paths accept only known kinds, formats and saved-screening ids', () => {
  const ux = load();
  assert.equal(ux.reportPath('deposit', SID, 'csv'), `/api/v1/intel/screen/report/deposit/${SID}?format=csv`);
  assert.equal(ux.reportPath('wallet', SID, 'json'), null);
  assert.equal(ux.reportPath('address', SID, 'docx'), null);
  assert.equal(ux.reportPath('address', SID, 'pdf'), `/api/v1/intel/screen/report/address/${SID}?format=pdf`);
  assert.equal(ux.reportPath('address', '../../etc/passwd', 'json'), null);
  assert.equal(ux.reportPath('address', undefined, 'json'), null);
});

test('nothing is shown for an unsaved or unknown screening', () => {
  const ux = load();
  const h = host();
  ux.mount(h, {kind: 'address'});
  ux.mount(h, {kind: 'alert', screening_id: SID});
  assert.equal(h.innerHTML, '');
});

test('the buttons ask the server for the saved report and show its answer', async () => {
  const calls = [];
  let fail = null;
  const ux = load(async (url, name) => { calls.push([url, name]); if (fail) throw new Error(fail); });
  const h = host();
  ux.mount(h, {kind: 'withdrawal', screening_id: SID});
  assert.match(h.innerHTML, /Download report \(JSON\)/);
  assert.match(h.innerHTML, /Download report \(CSV\)/);
  await h.parts['data-skyt=csv'].on.click();
  assert.deepEqual(calls[0], [`/api/v1/intel/screen/report/withdrawal/${SID}?format=csv`, 'amlpro-kyt-withdrawal-0123abcd.csv']);
  assert.match(h.parts['data-skyt-msg'].textContent, /not proof/);
  assert.match(h.parts['data-skyt-msg'].className, /success/);
  fail = 'Downloads and reports are part of the Pro plan.';
  await h.parts['data-skyt=json'].on.click();
  assert.equal(h.parts['data-skyt-msg'].textContent, fail);
  assert.match(h.parts['data-skyt-msg'].className, /error/);
  assert.equal(h.parts['data-skyt=json'].disabled, false);
});

test('the page loads the report module before the modules that use it', () => {
  const html = read('index.html');
  assert.ok(html.indexOf('screening-report.js') > -1);
  assert.ok(html.indexOf('screening-report.js') < html.indexOf('screening-case.js'));
  assert.ok(html.indexOf('screening-report.js') < html.indexOf('screening-transfer.js'));
  assert.match(read('screening-case.js'), /screeningReport\?\.mount\(host, subject\)/);
  assert.match(read('screening-transfer.js'), /screeningReport\?\.mount\(el\('stResult'\), \{kind: d\.direction/);
});
