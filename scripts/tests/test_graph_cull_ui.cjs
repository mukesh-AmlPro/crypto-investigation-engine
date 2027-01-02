'use strict';
// S12.20.04: at 100 % zoom a large fund-flow canvas puts only the addresses and lines near the screen in the page, and every address stays reachable by keyboard.
// SYNTHETIC TEST FIXTURE values only.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const read = name => readFileSync(join(__dirname, '../../frontend', name), 'utf8');
const flow = read('flow.js'), html = read('index.html');
const cut = (s, from, to) => { const a = s.indexOf(from), b = s.indexOf(to, a); assert.ok(a >= 0 && b > a, from); return s.slice(a, b); };

// The helpers between FC_CULL_MIN and fcRender, run against a 1000 x 600 screen.
function helpers(nodes, view = {k: 1, x: 0, y: 0}) {
  const el = {fcWrap: {clientWidth: 1000, clientHeight: 600}, fcStats: {textContent: ''}};
  const FC = {nodes: new Map(nodes.map(n => [n.id, n])), view, visible: new Set(nodes.map(n => n.id)), seed: nodes[0]?.id};
  const code = 'const FC_W = 200, FC_H = 58;' + cut(flow, 'const FC_CULL_MIN', 'function fcRender()');
  const api = new Function('FC', '$', 'requestAnimationFrame', 'fcDrawGraph', code +
    '; return {fcDrawWindow, fcNodeIn, fcCurveIn, fcNeedsDraw, fcDrawnNote, FC_CULL_MIN};')(FC, id => el[id], f => f(), () => {});
  return {FC, api, el};
}
const grid = n => Array.from({length: n}, (_, i) => ({id: 'eth|0x' + i, x: (i % 40) * 350, y: Math.floor(i / 40) * 84}));

test('small canvases and a hidden canvas draw everything', () => {
  const {api} = helpers(grid(10));
  assert.equal(api.FC_CULL_MIN, 300);
  assert.equal(api.fcDrawWindow(300), null, '300 addresses are all drawn');
  assert.deepEqual(api.fcDrawWindow(301), {x0: -1000, y0: -600, x1: 2000, y1: 1200}, 'the screen and one screen on each side');
  const hidden = helpers(grid(10)); hidden.el.fcWrap = {clientWidth: 0, clientHeight: 0};
  assert.equal(hidden.api.fcDrawWindow(5000), null, 'a canvas that is not on the page has no screen to cull against');
});

test('the drawn area follows zoom and pan in graph coordinates', () => {
  const {api} = helpers(grid(10), {k: 0.5, x: 100, y: -50});
  // screen in graph units: x from -200, y from 100, 2000 x 1200 wide
  assert.deepEqual(api.fcDrawWindow(1000), {x0: -2200, y0: -1100, x1: 3800, y1: 2500});
});

test('an address is drawn when any part of its card is inside; a line when its curve box touches the area', () => {
  const {api} = helpers([]), win = {x0: 0, y0: 0, x1: 1000, y1: 600};
  assert.ok(api.fcNodeIn({x: -99, y: 300}, win), 'the right edge of the card is inside');
  assert.ok(!api.fcNodeIn({x: -101, y: 300}, win));
  assert.ok(api.fcNodeIn({x: 500, y: 628}, win)); assert.ok(!api.fcNodeIn({x: 500, y: 630}, win));
  // a long line passing over the area from far left to far right
  assert.ok(api.fcCurveIn({sx: -5000, ex: 6000, c1: 0, c2: 1000, sy: 300, ey: 300}, 0, win));
  assert.ok(!api.fcCurveIn({sx: -5000, ex: -3000, c1: -4000, c2: -4000, sy: 300, ey: 300}, 0, win));
  assert.ok(api.fcCurveIn({sx: 100, ex: 200, c1: 150, c2: 150, sy: -20, ey: -20}, 24, win), 'the offset of a two-way line counts');
  assert.ok(!api.fcCurveIn({sx: 100, ex: 200, c1: 150, c2: 150, sy: -20, ey: -20}, 0, win));
});

test('the view is drawn again only when the screen leaves the drawn area or zooming in leaves less than half near it', () => {
  const nodes = grid(2000), h = helpers(nodes);
  h.FC.drawWin = h.api.fcDrawWindow(2000);
  h.FC.drawnCount = nodes.filter(n => h.api.fcNodeIn(n, h.FC.drawWin)).length;
  assert.equal(h.api.fcNeedsDraw(), false, 'nothing moved');
  h.FC.view.x = -900; assert.equal(h.api.fcNeedsDraw(), false, 'less than one screen of pan stays inside');
  h.FC.view.x = -1100; assert.equal(h.api.fcNeedsDraw(), true, 'the screen left the drawn area');
  h.FC.view = {k: 1, x: 0, y: 0};
  h.FC.view.k = 1.2; assert.equal(h.api.fcNeedsDraw(), false, 'zooming in a little keeps most drawn addresses near the screen');
  h.FC.view.k = 3; assert.equal(h.api.fcNeedsDraw(), true, 'zooming in far leaves less than half near the screen');
  h.FC.drawWin = null; assert.equal(h.api.fcNeedsDraw(), false, 'everything drawn: never drawn again for the view');
});

test('the status line says how many addresses are drawn and where the others are', () => {
  const h = helpers(grid(2000));
  h.FC.drawWin = {x0: 0, y0: 0, x1: 1, y1: 1}; h.FC.drawnCount = 67;
  assert.match(h.api.fcDrawnNote(), /67 drawn near the screen; .*"Go to address"/);
  h.FC.drawnCount = 2000; assert.equal(h.api.fcDrawnNote(), '');
  h.FC.drawWin = null; h.FC.drawnCount = 1; assert.equal(h.api.fcDrawnNote(), '');
});

test('the drawing keeps the root, the selection, the chosen addresses and the focused element; counts and exports use the whole graph', () => {
  const draw = cut(flow, 'function fcDrawGraph()', 'function fcApplyView()');
  assert.match(draw, /const keep = \[FC\.seed, FC\.sel, \.\.\.FC\.multi, focus\?\.dataset\.node\]/);
  assert.match(draw, /for \(const key of \[FC\.selEdge, focus\?\.dataset\.edge\]\)/, 'both addresses of the selected or focused line');
  assert.match(draw, /if \(!drawn\.has\(a\)\) return;/, 'cards come from the drawn set');
  assert.match(draw, /if \(!lineShown\(e, c, off\)\) continue;/); assert.match(draw, /if \(!lineShown\(l, c, 0\)\) return;/);
  assert.match(draw, /FC\.visible = visibleNodes;/, 'FC.visible (3D, GraphML, counts) stays every address the filters leave');
  assert.match(draw, /fcEdgeOrder\(edges\)/, 'transfer numbers come from all lines, so they do not change while panning');
  assert.match(cut(flow, 'function fcApplyView()', 'function fcFit()'), /if \(FC\.drawWin\) fcQueueDraw\(\);/);
  assert.match(cut(flow, "$('fcPng').addEventListener", 'cloneNode'), /fcFit\(\); fcEnsureDrawn\(\);/, 'the picture is made from the whole fitted graph');
  assert.match(cut(flow, 'function fcRender() {', 'function fcDrawGraph()'), /FC\.statsBase = .*visibleNodes\.size\} addresses/);
});

test('"Go to address" lists every address and moves the view, the evidence and the focus to it with a button', () => {
  assert.match(html, /<select class="field" id="fcJump" aria-label="Go to an address on the canvas"[^>]*>/);
  assert.match(html, /<button class="btn secondary" type="button" id="fcJumpGo"[^>]*>Go<\/button>/);
  const go = cut(flow, 'function fcGoTo(id)', 'function fcFillJump()');
  assert.match(go, /fcApplyView\(\);\s+fcSelectNode\(id\); fcRestoreGraphFocus\(id, null\);/);
  assert.match(cut(flow, 'function fcFillJump()', 'function fcRender()'), /\[\.\.\.\(FC\.visible \|\| \[\]\)\]/);
  assert.ok(!/\$\('fcJump'\)\.addEventListener\('change'/.test(flow), 'choosing with arrow keys does not move the focus away');
  assert.match(flow, /\$\('fcJump'\)\.addEventListener\('keydown', e => \{ if \(e\.key === 'Enter'\)/);
  assert.match(cut(flow, "$('fcTransfers').addEventListener('click'", 'function fcInitCompare'), /fcGoTo\(f\.dataset\.fcfocus\);/);
});

test('fcGoTo centres the address and the list names every address the filters leave, root first', () => {
  const sel = {dataset: {}, innerHTML: ''}, wrap = {clientWidth: 1000, clientHeight: 600}, calls = [];
  const FC = {nodes: new Map([['eth|0xb', {id: 'eth|0xb', net: 'eth', address: '0xb', x: 700, y: 84}], ['eth|0xa', {id: 'eth|0xa', net: 'eth', address: '0xa', x: 0, y: 0}],
    ['eth|0xc', {id: 'eth|0xc', net: 'eth', address: '0xc', x: 350, y: 0}]]), view: {k: 2, x: 0, y: 0}, seed: 'eth|0xb', visible: new Set(['eth|0xa', 'eth|0xb'])};
  const code = cut(flow, 'function fcGoTo(id)', 'function fcRender()');
  const api = new Function('FC', '$', 'fcApplyView', 'fcSelectNode', 'fcRestoreGraphFocus', 'fcTitle', 'netName', 'short', 'escapeHtml', code + '; return {fcGoTo, fcFillJump};')(
    FC, id => ({fcWrap: wrap, fcJump: sel})[id], () => calls.push('view'), id => calls.push('select ' + id), id => calls.push('focus ' + id),
    n => 'Title ' + n.address, () => 'Ethereum', a => a, s => String(s));
  api.fcGoTo('eth|0xb');
  assert.deepEqual(FC.view, {k: 2, x: 500 - 1400, y: 300 - 168});
  assert.deepEqual(calls, ['view', 'select eth|0xb', 'focus eth|0xb']);
  api.fcFillJump();
  const values = [...sel.innerHTML.matchAll(/value="([^"]*)"/g)].map(m => m[1]);
  assert.deepEqual(values, ['', 'eth|0xb', 'eth|0xa'], 'root first; an address hidden by filters is not listed');
  assert.match(sel.innerHTML, /Go to address \(2\)/);
  sel.innerHTML = 'kept'; api.fcFillJump(); assert.equal(sel.innerHTML, 'kept', 'filled once until the canvas is drawn again');
});
