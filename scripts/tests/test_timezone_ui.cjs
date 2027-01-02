'use strict';
// Display time zone shared by the eight tools (frontend/timezone.js, S12.21). Synthetic times only.
process.env.TZ = 'Asia/Kolkata'; // fixed device zone for the test: UTC+05:30, no daylight saving
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '../../frontend/timezone.js'), 'utf8');

function load({saved = null, blocked = false, texts = []} = {}) {
  let stored = saved, ready = null, inserted = '';
  const button = {attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, addEventListener(ev, f) { this['on' + ev] = f; }};
  const nodes = texts.map(t => ({nodeValue: t}));
  const events = [];
  const document = {
    addEventListener(ev, f) { if (ev === 'DOMContentLoaded') ready = f; },
    querySelector: sel => sel === 'header.top .topright' ? {insertAdjacentHTML(_, html) { inserted += html; }} : null,
    getElementById: id => id === 'timeZoneToggle' ? button : null,
    body: {},
    createTreeWalker() { let i = 0; return {nextNode: () => nodes[i++] || null}; },
    dispatchEvent(e) { events.push(e); }
  };
  const ctx = {
    document, CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init.detail; } },
    Intl, localStorage: {
      getItem(k) { if (blocked) throw new Error('blocked'); return k === 'amlpro_time_zone' ? stored : null; },
      setItem(k, v) { if (blocked) throw new Error('blocked'); if (k === 'amlpro_time_zone') stored = v; }
    }
  };
  ctx.window = ctx;
  vm.runInNewContext(SOURCE, ctx);
  return {api: ctx.amlproTime, ready: () => ready(), button, nodes, events, stored: () => stored, inserted: () => inserted};
}

test('times show the device zone by default with its UTC offset, and UTC when chosen', () => {
  const {api} = load();
  assert.equal(api.zone(), 'local');
  assert.equal(api.format('2027-01-02T16:11:30Z'), '2027-01-02 21:41:30 UTC+05:30');
  assert.equal(api.formatIn('2027-01-02T16:11:30+00:00', 'utc'), '2027-01-02 16:11:30 UTC');
  assert.equal(api.formatIn(Date.UTC(2026, 11, 31, 23, 59, 5), 'utc'), '2026-12-31 23:59:05 UTC');
  assert.equal(load({saved: 'utc'}).api.format('2027-01-02T16:11:30Z'), '2027-01-02 16:11:30 UTC');
});

test('offsets west of UTC and whole hours are written with a sign and minutes', () => {
  const {api} = load();
  assert.equal(api.offsetLabel(0), 'UTC');
  assert.equal(api.offsetLabel(330), 'UTC+05:30');
  assert.equal(api.offsetLabel(-300), 'UTC-05:00');
  assert.equal(api.offsetLabel(-210), 'UTC-03:30');
});

test('missing, unreadable and date-only values are not turned into a wrong time', () => {
  const {api} = load();
  for (const v of [null, undefined, '']) assert.equal(api.format(v), '—');
  assert.equal(api.format('not a time'), 'not a time');
  assert.equal(api.format('2026-12-31'), '2026-12-31'); // a calendar day has no zone and must not move to the day before
  assert.equal(api.formatIn('2026-12-31', 'utc'), '2026-12-31');
});

test('an unknown or unreadable saved choice falls back to the device zone; blocked storage still works', () => {
  assert.equal(load({saved: 'mars'}).api.zone(), 'local');
  const b = load({blocked: true});
  assert.equal(b.api.zone(), 'local');
  assert.equal(b.api.setZone('utc'), true);
  assert.equal(b.api.format('2027-01-02T16:11:30Z'), '2027-01-02 16:11:30 UTC');
});

test('the header button names the zone, switches it, remembers it and rewrites times already on screen', () => {
  const t = load({texts: []});
  const shownLocal = t.api.format('2027-01-02T16:11:30Z');
  const other = t.api.format('2026-06-01T00:00:00Z');
  t.nodes.push({nodeValue: `Checked ${shownLocal} · next ${other}`}, {nodeValue: 'No time here'}, {nodeValue: '2026-12-31'});
  t.ready();
  assert.match(t.inserted(), /id="timeZoneToggle"/);
  assert.match(t.inserted(), /aria-label="Time zone of shown times"/);
  assert.equal(t.button.textContent, 'Local');
  assert.equal(t.button.attrs['aria-pressed'], 'false');
  assert.match(t.button.title, /Asia\/(Kolkata|Calcutta)/); // ICU may use either name
  t.button.onclick();
  assert.equal(t.api.zone(), 'utc');
  assert.equal(t.stored(), 'utc');
  assert.equal(t.button.textContent, 'UTC');
  assert.equal(t.button.attrs['aria-pressed'], 'true');
  assert.equal(t.nodes[0].nodeValue, 'Checked 2027-01-02 16:11:30 UTC · next 2026-06-01 00:00:00 UTC');
  assert.equal(t.nodes[1].nodeValue, 'No time here');
  assert.equal(t.nodes[2].nodeValue, '2026-12-31');
  assert.equal(t.events.at(-1).detail.zone, 'utc');
  t.button.onclick(); // and back: the rewritten texts are found again
  assert.equal(t.stored(), 'local');
  assert.equal(t.nodes[0].nodeValue, `Checked ${shownLocal} · next ${other}`);
});

test('setting the same or an unknown zone changes nothing', () => {
  const {api} = load();
  assert.equal(api.setZone('local'), false);
  assert.equal(api.setZone('EST'), false);
  assert.equal(api.zone(), 'local');
});

test('the workspace loads the setting and shared time helpers use it', () => {
  const root = path.join(__dirname, '../../frontend');
  const page = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  assert.match(page, /<script src="timezone\.js" defer><\/script>/);
  assert.match(fs.readFileSync(path.join(root, 'intel.js'), 'utf8'), /function fmtTime\(v\) \{ if \(typeof amlproTime !== 'undefined' && amlproTime\) return amlproTime\.format\(v\);/);
  assert.match(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), /function caseDate\(v\)\{if\(typeof amlproTime!=='undefined'&&amlproTime\)return amlproTime\.format\(v\);/);
  for (const f of ['source-health.js', 'history-coverage-ui.js']) assert.match(fs.readFileSync(path.join(root, f), 'utf8'), /amlproTime\.format\(/, f);
});
