const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/assistant-evidence-citations.js'), 'utf8');
const escapeHtml = value => String(value).replace(/[&<>"']/g, ch => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[ch]));
function api(extra = {}) {
  const context = vm.createContext({escapeHtml, ...extra});
  vm.runInContext(source, context, {filename: 'assistant-evidence-citations.js'});
  return context.assistantEvidenceCitations;
}

test('wallet explanation IDs resolve only to evidence records returned by the profile', () => {
  const html = api().renderEvidenceExplanation({
    findings: [{title: 'Repeated outgoing transfers', evidence_ids: ['E1']}],
    evidence: [{id: 'E1', network: 'ethereum', tx_hash: '0x' + 'a'.repeat(64), block: 1234,
      timestamp: '2026-12-01T10:00:00Z', source: 'public history provider', retrieved_at: '2026-12-01T10:01:00Z'}]
  });
  assert.match(html, /Repeated outgoing transfers/);
  assert.match(html, /Returned evidence IDs: E1/);
  assert.match(html, /public history provider/);
  assert.match(html, /ethereum/);
  assert.match(html, /1234/);
  assert.match(html, /2026-12-01T10:01:00Z/);
  assert.match(html, /0x[a]{64}/);
});

test('missing findings or evidence register fields are capability gaps, not empty evidence', () => {
  const html = api().renderEvidenceExplanation({status: 'ok'});
  assert.match(html, /did not include findings/);
  assert.match(html, /did not include the evidence register/);
  assert.doesNotMatch(html, /No supported wallet-assistant findings were returned/);
});

test('explicitly empty findings do not imply low risk and missing register records stay visible', () => {
  const empty = api().renderEvidenceExplanation({findings: [], evidence: []});
  assert.match(empty, /No supported wallet-assistant findings were returned/);
  assert.match(empty, /not a no-risk result/);

  const missing = api().renderEvidenceExplanation({
    findings: [{title: 'Observed pattern', evidence_ids: ['E9']}], evidence: []
  });
  assert.match(missing, /Evidence register record\(s\) not returned for ID\(s\): E9/);
});

test('findings without IDs and invalid evidence records are reported as degraded data', () => {
  const html = api().renderEvidenceExplanation({
    findings: [{title: 'Finding without ID array'}],
    evidence: [{network: 'ethereum', tx_hash: '0x' + 'b'.repeat(64)}]
  });
  assert.match(html, /Evidence IDs were not returned for this finding/);
  assert.match(html, /stable ID was unavailable/);
});

test('escapes all returned assistant text and evidence fields', () => {
  const html = api().renderEvidenceExplanation({
    findings: [{title: '<script>alert(1)</script>', evidence_ids: ['E1']}],
    evidence: [{id: 'E1', network: '<b>ethereum</b>', tx_hash: '<img src=x onerror=alert(1)>',
      source: '<svg onload=alert(1)>', retrieved_at: '2026-12-01T10:01:00Z'}]
  });
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /&lt;svg onload=alert\(1\)&gt;/);
  assert.doesNotMatch(html, /<script>|<img src=x|<svg onload/);
});

test('transaction and selected-path explanations remain explicitly unavailable', () => {
  const html = api().renderEvidenceExplanation({findings: [], evidence: []});
  assert.match(html, /does not generate explanations for standalone transactions or selected graph paths/);
  assert.match(html, /APIs do not return an evidence-linked explanation payload/);
});

test('loading and failed-profile states are visible and react to wallet response changes', () => {
  const callbacks = [];
  const elements = {};
  const target = {insertAdjacentHTML(_position, html) {
    elements.wAssistantEvidenceCitations = {innerHTML: html};
  }};
  const message = {
    textContent: '', hasError: false, isHidden: false,
    classList: {contains(name) { return name === 'error' ? message.hasError : name === 'hidden' ? message.isHidden : false; }}
  };
  elements.wAssistant = target; elements.walletMessage = message;
  const document = {
    getElementById(id) { return elements[id] || null; },
    addEventListener() {}
  };
  class Observer {
    constructor(callback) { this.callback = callback; callbacks.push(this); }
    observe() {}
  }
  const context = vm.createContext({escapeHtml, document, MutationObserver: Observer, W: {profile: null}});
  vm.runInContext(source, context, {filename: 'assistant-evidence-citations.js'});
  context.assistantEvidenceCitations.install();
  const panel = elements.wAssistantEvidenceCitations;
  assert.match(panel.innerHTML, /Loading wallet explanation evidence/);

  message.textContent = 'Retrieving wallet profile…';
  callbacks[1].callback();
  assert.match(panel.innerHTML, /Loading wallet explanation evidence/);

  context.W.profile = {assistant: {findings: [], evidence: []}};
  callbacks[0].callback();
  assert.match(panel.innerHTML, /No supported wallet-assistant findings were returned/);

  // The page hides the message after a successful lookup and leaves its "Retrieving …" text in place.
  message.isHidden = true;
  callbacks[1].callback();
  assert.match(panel.innerHTML, /No supported wallet-assistant findings were returned/);
  message.isHidden = false;

  message.hasError = true;
  callbacks[1].callback();
  assert.match(panel.innerHTML, /wallet profile request failed/);
});

test('duplicate evidence IDs stay unresolved while unique records remain visible', () => {
  const html = api().renderEvidenceExplanation({
    findings: [{title:'Synthetic', evidence_ids:['E1', 'E2']}],
    evidence: [
      {id:'E1', tx_hash:'first-hash'}, {id:'E1', tx_hash:'second-hash'},
      {id:'E1', tx_hash:'third-hash'}, {id:'E2', tx_hash:'unique-hash'}
    ]
  });
  assert.match(html, /Duplicate evidence ID omitted: E1/);
  assert.doesNotMatch(html, /first-hash|second-hash|third-hash/);
  assert.match(html, /unique-hash/);
});
