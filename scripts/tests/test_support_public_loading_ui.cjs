'use strict';
// S9.5.02 rule drafts, S11.9.02 support, S13.2.01 scam patterns, S10.15.03 recovery check, S12.15.01 loading. SYNTHETIC TEST FIXTURE values only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');
const test = require('node:test');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const boxes = {}, timers = [];
const box = tagName => ({tagName, innerHTML: '', get childElementCount() { return this.innerHTML ? 1 : 0; }, textContent: '', querySelector() { return this.innerHTML.includes('data-ld') ? {set outerHTML(v) { box.late = v; }} : null; }});
const ctx = createContext({signedInUser: {role: 'investigator'}, document: {addEventListener() {}, getElementById: id => boxes[id] || null}, window: {addEventListener() {}}, escapeHtml: esc, fmtTime: esc, setTimeout: (f, ms) => timers.push([f, ms])});
for (const f of ['monitor-custom-rules.js', 'support.js', 'scam-patterns.js', 'recovery-scams.js', 'loading.js']) runInContext(read(f), ctx);
const bad = '"><img src=x onerror=alert(1)>';
const safe = out => { assert.doesNotMatch(out, /<img/); assert.doesNotMatch(out, /undefined|NaN|\[object/); return out; };

test('rule draft: what is missing is loud and nothing claims to be saved', () => {
  const d = {fields: [{field: bad, value: true, from: bad}, {field: 'direction', value: 'out', from: 'leaves'}], not_understood: [{text: bad, why: bad}], notes: [bad], missing: ['a severity'], rule: {}, note: bad};
  const out = safe(ctx.customRulesUi.draftHtml(d));
  assert.match(out, /These parts are not in the rule/); assert.match(out, /save it yourself/); assert.match(out, /Still to choose: a severity/); assert.match(out, /<td>outgoing<\/td>/);
  const none = safe(ctx.customRulesUi.draftHtml({...d, rule: null, fields: []}));
  assert.match(none, /No draft was made/); assert.doesNotMatch(none, /save it yourself/);
  const form = safe(ctx.customRulesUi.html({rules: [], cats: [], max: 0, draftText: bad, draft: d}));
  assert.match(form, /data-do="draft" disabled/);
  assert.match(read('riskrules.js'), /kind: 'risk'/);
});
test('support: buttons by role, closed requests have none', () => {
  const r = {id: bad, subject: bad, topic_name: bad, status: 'waiting', from: bad, updated_at: bad, messages: [{by: 'you', body: bad, at: bad}, {by: 'support', body: bad, at: bad}]};
  const mine = safe(ctx.supportListHtml([r], false)), admin = safe(ctx.supportListHtml([r], true));
  assert.match(mine, /data-sup-do="messages"/); assert.doesNotMatch(mine, /data-sup-do="close"/); assert.match(admin, /data-sup-do="answer"/); assert.match(admin, /data-sup-do="close"/);
  assert.doesNotMatch(safe(ctx.supportListHtml([{...r, status: 'closed'}], true)), /<button/); assert.match(ctx.supportListHtml([], false), /not sent a request/);
  assert.match(read('support.js'), /Never send a recovery phrase/);
});
test('scam patterns: hostile text and links', () => {
  const l = {title: bad, count: 54023, unit: bad, source: bad, date: bad, licence: bad, url: 'javascript:alert(1)', credit: bad, limit: bad, tables: [{title: bad, note: bad, rows: [{name: bad, count: 2}]}]};
  const out = safe(ctx.scamPatternsHtml({note: bad, lists: [l]}));
  assert.match(out, /54,023/); assert.doesNotMatch(out, /javascript:/); assert.match(ctx.scamPatternsHtml({note: '', lists: [{...l, url: 'https://a.example/x'}]}), /href="https:/);
});
test('recovery check: not listed never reads as safe', () => {
  const d = {signs: [], websites: [{website: bad, listed: false}], wallets: [{address: bad, listed: false}], summary: bad, note: bad, list_date: bad, source: {name: bad, licence: bad}};
  const calm = safe(ctx.recoveryCheckHtml(d));
  assert.equal(calm.match(/This does not mean that it is safe/g).length, 2); assert.doesNotMatch(calm, /msg ok|msg err/);
  const alarm = safe(ctx.recoveryCheckHtml({...d, signs: [{title: bad, why: bad}], wallets: [{address: bad, listed: true, label: bad, source: bad}]}));
  assert.match(alarm, /msg err/); assert.match(alarm, /Warning signs in the text/);
  assert.match(read('recovery-scams.js'), /nothing is known about this offer/);
});
test('loading: named for a screen reader, bars hidden from it, still content stays', () => {
  const out = safe(ctx.loadingHtml(bad, 99));
  assert.match(out, /role="status">Loading/); assert.equal(out.match(/aria-hidden="true"/g).length, 6);
  Object.assign(boxes, {wlTable: box('DIV'), caseRows: box('TBODY'), cuList: {...box('DIV'), childElementCount: 1, innerHTML: '<p>old</p>'}});
  ctx.loadingUi.show('watchlist'); ctx.loadingUi.show('cases'); ctx.loadingUi.show('customers'); ctx.loadingUi.show('nowhere'); boxes.ccStats = box('DIV'); ctx.loadingUi.show('control'); assert.equal(boxes.ccStats.innerHTML, '');
  assert.match(boxes.wlTable.innerHTML, /your watchlist/); assert.match(boxes.caseRows.innerHTML, /^<tr data-ld-row><td colspan/); assert.equal(boxes.cuList.innerHTML, '<p>old</p>');
  assert.equal(timers.length, 2); assert.ok(timers[0][1] > 120000); timers[0][0](); assert.match(box.late, /do not read it as empty/);
});
test('loading: every part exists, and motion stops on request', () => {
  const html = read('index.html') + ['caseplaybooks.js', 'support.js'].map(read).join('');
  for (const parts of Object.values(ctx.loadingUi.PARTS)) for (const id of Object.keys(parts)) assert.ok(html.includes(`id="${id}"`), id);
  const css = read('workspace.css');
  assert.match(css, /prefers-reduced-motion:reduce\)\{\.ld-bar\{animation:none/); assert.match(css, /\.ld\{[^}]*min-height/);
  for (const f of ['support.js', 'loading.js']) assert.equal(read('index.html').split(`src="${f}"`).length, 2, f);
});
