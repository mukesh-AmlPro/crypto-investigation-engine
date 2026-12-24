const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/assistant-evidence-gaps.js'), 'utf8');
const escapeHtml = value => String(value).replace(/[&<>"']/g, ch => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[ch]));

function guidanceApi(extra = {}) {
  const context = vm.createContext({escapeHtml, ...extra});
  vm.runInContext(source, context, {filename: 'assistant-evidence-gaps.js'});
  return context.assistantEvidenceGapGuidance;
}

test('missing S9.7 fields are unavailable, not interpreted as empty or complete', () => {
  const html = guidanceApi().renderGuidance({findings: []});
  assert.match(html, /did not include evidence_gaps/);
  assert.match(html, /did not include next_steps/);
  assert.doesNotMatch(html, /No deterministic evidence gaps were returned/);
  assert.doesNotMatch(html, /No deterministic next steps were returned/);
});

test('explicit empty arrays report only that no deterministic entries were returned', () => {
  const html = guidanceApi().renderGuidance({evidence_gaps: [], next_steps: []});
  assert.match(html, /No deterministic evidence gaps were returned/);
  assert.match(html, /No deterministic next steps were returned/);
  assert.doesNotMatch(html, /complete history|no activity|no risk/i);
});

test('renders only server-returned gap and step IDs and links next action to known gap', () => {
  const html = guidanceApi().renderGuidance({
    evidence_gaps: [{id: 'history_coverage_incomplete', missing: 'Remaining history pages', observed: 'Provider indicated more pages.'}],
    next_steps: [{id: 'retrieve_remaining_history', action: 'Retrieve the remaining history.', evidence_gap_ids: ['history_coverage_incomplete']}]
  });
  assert.match(html, /history_coverage_incomplete/);
  assert.match(html, /retrieve_remaining_history/);
  assert.match(html, /Addresses evidence gap\(s\): history_coverage_incomplete/);
  assert.match(html, /not findings, attribution, risk scores/);
});

test('escapes server strings and exposes references to missing gap records as degraded data', () => {
  const html = guidanceApi().renderGuidance({
    evidence_gaps: [{id: 'gap-1', missing: '<script>alert(1)</script>', observed: 'Provider said &amp;'}],
    next_steps: [{id: 'step-1', action: '<img src=x onerror=alert(1)>', evidence_gap_ids: ['gap-1', 'gap-missing']}]
  });
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /gap ID\(s\) not present in evidence_gaps: gap-missing/);
  assert.doesNotMatch(html, /<script>|<img src=x/);
});

test('omits malformed unstable records and reports incomplete API shape', () => {
  const html = guidanceApi().renderGuidance({
    evidence_gaps: [{missing: 'no stable id', observed: 'observation'}],
    next_steps: [{id: 'step-1', action: 'Action without links'}]
  });
  assert.match(html, /stable ID or evidence description was unavailable/);
  assert.match(html, /stable ID, action, or evidence-gap links were unavailable/);
  assert.match(html, /No valid next-step records were returned/);
});

test('loading and profile-error states are explicit and can refresh from the wallet assistant result', () => {
  const callbacks = [];
  const elements = {};
  const target = {
    insertAdjacentHTML(_position, html) { elements.wAssistantEvidenceGaps = {innerHTML: html}; }
  };
  const message = {
    textContent: '',
    hasError: false,
    isHidden: false,
    classList: {contains(name) { return name === 'error' ? message.hasError : name === 'hidden' ? message.isHidden : false; }}
  };
  elements.wAssistant = target;
  elements.walletMessage = message;
  const document = {
    getElementById(id) { return elements[id] || null; },
    addEventListener(_type, callback) { this.ready = callback; }
  };
  class Observer {
    constructor(callback) { this.callback = callback; callbacks.push(this); }
    observe() {}
  }
  const context = vm.createContext({escapeHtml, document, MutationObserver: Observer, W: {profile: null}});
  vm.runInContext(source, context, {filename: 'assistant-evidence-gaps.js'});
  context.assistantEvidenceGapGuidance.install();
  const panel = elements.wAssistantEvidenceGaps;
  assert.match(panel.innerHTML, /Loading evidence-gap guidance/);

  message.textContent = 'Retrieving wallet profile…';
  callbacks.find(observer => observer.callback).callback();
  assert.match(panel.innerHTML, /Loading evidence-gap guidance/);

  context.W.profile = {assistant: {evidence_gaps: [], next_steps: []}};
  callbacks[0].callback();
  assert.match(panel.innerHTML, /No deterministic evidence gaps were returned/);

  // The page hides the message after a successful lookup and leaves its "Retrieving …" text in place.
  message.isHidden = true;
  callbacks[1].callback();
  assert.match(panel.innerHTML, /No deterministic evidence gaps were returned/);
  message.isHidden = false;

  message.hasError = true;
  callbacks[1].callback();
  assert.match(panel.innerHTML, /wallet profile request failed/);
});


test('duplicate gap and step IDs never resolve by response order', () => {
  const gap = {id:'<gap>', missing:'ambiguous detail', observed:'synthetic'};
  const step = {id:'duplicate', action:'ambiguous action', evidence_gap_ids:['<gap>']};
  const html = guidanceApi().renderGuidance({
    evidence_gaps:[gap, gap, gap, {...gap,id:'unique',missing:'known detail'}],
    next_steps:[step, step, {id:'valid',action:'Check source',evidence_gap_ids:['<gap>', 'unique', 'unique', null, ' ']}]
  });
  assert.match(html, /Duplicate evidence gap ID omitted: &lt;gap&gt;/);
  assert.match(html, /Duplicate next step ID omitted: duplicate/);
  assert.match(html, /Invalid evidence-gap links omitted for step: valid/);
  assert.match(html, /Addresses evidence gap\(s\): unique<\/p>/);
  assert.doesNotMatch(html, /<gap>|ambiguous detail|ambiguous action|not present in evidence_gaps/);
});
