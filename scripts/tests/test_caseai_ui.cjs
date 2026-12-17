'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;')};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/caseai.js'), 'utf8'), ctx);
const ux = ctx.caseAiUx;

test('citations render, removed sentences and flags are shown, text is escaped', () => {
  const html = ux.resultHtml({provider: 'ollama', model: 'm', summary: 'Funds reached <b>X</b> [E2].', flags: ["'99' is not in E2"],
    sentences_removed: ['Unsupported.'], evidence: [{id: 'E2', text: 'Funds reached X'}]});
  assert.match(html, /<sup class="mono">\[E2\]<\/sup>/);
  assert.match(html, /&lt;b>X/);
  assert.match(html, /1 sentence\(s\) removed/);
  assert.match(html, /'99' is not in E2/);
  assert.match(html, /Save as Automated finding/);
});

test('no save button when nothing survived validation', () => {
  assert.doesNotMatch(ux.resultHtml({provider: 'p', model: 'm', summary: '', evidence: []}), /caiSave/);
});

test('instruction-like evidence is reported to the analyst and escaped (S9.13.01)', () => {
  const html = ux.resultHtml({provider: 'p', model: 'm', summary: 'x [E1].', evidence: [],
    prompt_injection_review: [{evidence_id: 'E3', reasons: ['override', '<script>']}]});
  assert.match(html, /Instruction-like text was found in 1 evidence item\(s\)/);
  assert.match(html, /E3 \(override, &lt;script>\)/);
  assert.doesNotMatch(ux.resultHtml({provider: 'p', model: 'm', summary: 'x', evidence: []}), /Instruction-like/);
});

test('removed attribution claims are shown to the analyst (S9.13.02)', () => {
  const html = ux.resultHtml({provider: 'p', model: 'm', summary: 'x [E1].', evidence: [],
    attributions_removed: [{entity: 'Lazarus <Group>', citations: ['E1'], reason: 'r'}]});
  assert.match(html, /1 attribution claim\(s\) removed because the cited evidence does not name that entity: Lazarus &lt;Group> \(E1\)/);
});

test('summary and handover list what the case does not establish (S9.13.03)', () => {
  const items = [{topic: 'sanctions data', statement: 'No sanctions dataset <loaded>'}];
  assert.match(ux.resultHtml({provider: 'p', model: 'm', summary: 'x [E1].', evidence: [], uncertainty: items}),
    /<h3>What is not established<\/h3><ul><li>No sanctions dataset &lt;loaded><\/li>/);
  assert.match(ux.handoverHtml({recorded_activity: [], open_questions: [], next_steps: [], evidence: [], uncertainty: items}),
    /What is not established/);
  assert.doesNotMatch(ux.handoverHtml({recorded_activity: [], open_questions: [], next_steps: [], evidence: []}), /What is not established/);
});

test('each deterministic check can be rated right or wrong (S9.13.04)', () => {
  const html = ux.resultHtml({provider: 'p', model: 'm', summary: 'x [E1].', evidence: [], flags: ["name 'X' is not in E1"],
    attributions_removed: [{entity: 'Y', reason: "'Y' is not named in E2"}]});
  assert.match(html, /Rate these checks \(2\)/);
  assert.match(html, /data-fb-kind="flag" data-fb-verdict="wrong" data-fb-item="name 'X' is not in E1">Wrong<\/button>/);
  assert.match(html, /data-fb-kind="attribution_removed" data-fb-verdict="correct"/);
  assert.doesNotMatch(ux.resultHtml({provider: 'p', model: 'm', summary: 'x', evidence: []}), /Rate these checks/);
});
