'use strict';
const test = require('node:test'); const assert = require('node:assert/strict'); const fs = require('node:fs'); const path = require('node:path');
require('../../frontend/heroflow.js');
const {project, start} = globalThis.amlproHeroFlow;
const html = fs.readFileSync(path.join(__dirname, '../../frontend/home.html'), 'utf8');
const points = [...html.matchAll(/class="hf-n [a-z]" data-id="([a-z]+)" data-p="([^"]+)"/g)].map(m => [m[1], m[2].split(',').map(Number)]);

test('the drawing in the page is exactly the flat view', () => {
  assert.equal(points.length, 7);
  for (const [id, p] of points) {
    const q = project(p, start(true));
    assert.ok(html.includes(`transform="translate(${Math.round(q.x)} ${Math.round(q.y)})"`) || Math.abs(q.x % 1) === 0.5 || Math.abs(q.y % 1) === 0.5, id);
  }
});

test('every point stays inside the frame in both views and at each end of the rotation', () => {
  for (const view of [start(true), start(false), {...start(false), yaw: 1.25}, {...start(false), yaw: -1.25}]) {
    for (const [id, p] of points) { const q = project(p, view); assert.ok(q.x > 20 && q.x < 620 && q.y > 20 && q.y < 385, `${id} ${JSON.stringify(q)}`); }
  }
});

test('nearer points are drawn larger in 3D only', () => {
  const near = project([0, 0, 5], start(false)), far = project([0, 0, -5], start(false));
  assert.ok(near.k > far.k); assert.equal(project([0, 0, 5], start(true)).k, 1);
});

// S12.17.02: when the dots may move, with a small stand-in for the page.
function run(device = {}, {small = false, reduced = false, battery} = {}) {
  const el = () => ({dataset: {}, style: {}, attrs: {}, on: {}, hidden: false, textContent: '', classList: {contains: () => false, toggle() {}}, setAttribute(k, v) { this.attrs[k] = v; }, append() {}, addEventListener(k, f) { this.on[k] = f; }, querySelector: () => el()});
  const pause = el(), other = el(), parts = el(), point = Object.assign(el(), {dataset: {id: 'a', p: '0,0,0', tag: 't', title: 'n', text: 'x'}}), line = Object.assign(el(), {dataset: {from: 'a', to: 'a'}});
  pause.dataset.hf = 'pause';
  const lists = {'.hf-n': [point], '.hf-e': [line], '.hf-a': [el()], '[data-hf]': [pause]}, queries = {};
  const box = {classList: {toggle() {}}, querySelector: s => s === '[data-hf="pause"]' ? pause : s === '.hf-parts' ? parts : other, querySelectorAll: s => lists[s]};
  const state = {frames: 0, requests: 0, pause, parts, queries};
  const window = {addEventListener() {}};
  require('node:vm').runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/heroflow.js'), 'utf8'), {window, document: {getElementById: id => id === 'heroFlow' ? box : el(), createElementNS: el, addEventListener() {}, hidden: false},
    matchMedia: q => queries[q] = {matches: q.includes('reduced') ? reduced : small, on: {}, addEventListener(k, f) { this.on[k] = f; }}, requestAnimationFrame: () => ++state.frames, cancelAnimationFrame: () => { state.frames = 0; }, performance: {now: () => 0},
    navigator: {hardwareConcurrency: 8, ...device, ...(battery ? {getBattery: async () => battery} : {})}, fetch: () => state.requests++, XMLHttpRequest: function () { state.requests++; }});
  return state;
}

test('the dots move by themselves only on a large screen with a capable device', () => {
  assert.equal(run().frames, 1);
  for (const [device, page] of [[{}, {small: true}], [{connection: {saveData: true}}, {}], [{deviceMemory: 2}, {}], [{hardwareConcurrency: 2}, {}]]) {
    const s = run(device, page);
    assert.equal(s.frames, 0); assert.equal(s.pause.textContent, 'Play'); assert.equal(s.pause.attrs['aria-pressed'], 'true');
    s.pause.on.click(); assert.equal(s.frames, 1, 'Play still starts them'); assert.equal(s.pause.textContent, 'Pause');
  }
});

test('reduced motion never starts them, and nothing is requested', () => {
  const s = run({}, {reduced: true});
  s.pause.on.click(); s.pause.on.click();
  assert.equal(s.frames, 0); assert.equal(s.pause.hidden, true); assert.equal(s.parts.style.display, 'none'); assert.equal(s.requests, 0);
});

test('a nearly empty battery stops them, but not after the visitor chose', async () => {
  const battery = {level: 0.1, charging: false, on: {}, addEventListener(k, f) { this.on[k] = f; }};
  const s = run({}, {battery}); await new Promise(r => setTimeout(r));
  assert.equal(s.frames, 0);
  battery.charging = true; battery.on.chargingchange(); assert.equal(s.frames, 1);
  s.pause.on.click(); assert.equal(s.frames, 0); battery.on.levelchange(); assert.equal(s.frames, 0, 'Pause is kept');
});

test('turning a phone to a wide screen does not override the visitor', () => {
  const s = run({}, {small: true}), wide = s.queries['(max-width: 700px)'];
  wide.matches = false; wide.on.change(); assert.equal(s.frames, 1);
  s.pause.on.click(); wide.matches = true; wide.on.change(); wide.matches = false; wide.on.change(); assert.equal(s.frames, 0);
});

test('the drawing says that it is no live data, and every point can be reached with the keyboard', () => {
  assert.match(html, /Illustrative visualisation · not live data/);
  assert.equal((html.match(/class="hf-n [a-z]"[^>]*role="button" tabindex="0"/g) || []).length, 7);
});
