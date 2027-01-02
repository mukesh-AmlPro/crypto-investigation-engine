'use strict';
// S12.20.04: a large fund-flow canvas paints less when zoomed far out, and the minimap is not drawn again on every step of the view.
// SYNTHETIC TEST FIXTURE values only.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const read = name => readFileSync(join(__dirname, '../../frontend', name), 'utf8');
const flow = read('flow.js'), pro = read('flowpro.js');
const cut = (s, from, to) => { const a = s.indexOf(from), b = s.indexOf(to, a); assert.ok(a >= 0 && b > a, from); return s.slice(a, b); };

// A small stand-in for the minimap box: it counts how often the dots are written and keeps the attributes of the view frame.
function page(nodes) {
  const writes = [], frame = {attrs: {}, setAttribute(a, v) { this.attrs[a] = v; }};
  let svg = null;
  const box = {style: {}, get innerHTML() { return writes.at(-1) || ''; }, set innerHTML(html) {
    writes.push(html);
    if (!html) { svg = null; return; }
    const data = {}; for (const [, k, v] of html.matchAll(/data-(\w+)="([^"]*)"/g)) data[k] = v;
    frame.attrs = {}; svg = {dataset: data, querySelector: q => q === 'rect.fc-mini-view' ? frame : null};
  }, querySelector: q => q === 'svg' ? svg : null};
  const classes = new Set(), el = {fcMini: box, fcWrap: {clientWidth: 1000, clientHeight: 600}, fcVp: {setAttribute() {}}, fcZoomPct: {textContent: ''},
    fcSvg: {classList: {toggle(c, on) { on ? classes.add(c) : classes.delete(c); }, contains: c => classes.has(c)}}};
  const FC = {nodes: new Map(nodes.map(n => [n.id, n])), hidden: new Set(), seed: nodes[0]?.id, view: {k: 1, x: 0, y: 0}, miniStale: true};
  const code = cut(flow, 'const FC_W = 200', 'const FC_BAD_CATEGORIES') + cut(flow, 'function fcApplyView()', 'function fcFit()') +
    cut(pro, 'function fcMiniFrame', '// ------------------------------------------------------------------ ranked path discovery');
  const api = new Function('FC', '$', 'fcNodeClass', code + '; return {fcApplyView, fcMinimap, FC_FAR_ZOOM};')(FC, id => el[id], () => '');
  return {FC, api, writes, frame, classes};
}
const nodes = n => Array.from({length: n}, (_, i) => ({id: 'eth|0x' + i, x: (i % 10) * 350, y: Math.floor(i / 10) * 84}));

test('names, labels, circles and arrow heads are not painted below the far zoom, and come back when zooming in', () => {
  const p = page(nodes(3));
  p.FC.view.k = p.api.FC_FAR_ZOOM - 0.01; p.api.fcApplyView(); assert.ok(p.classes.has('fc-far'));
  p.FC.view.k = p.api.FC_FAR_ZOOM; p.api.fcApplyView(); assert.ok(!p.classes.has('fc-far'));
  assert.ok(p.api.FC_FAR_ZOOM * 12 < 4.5, 'the names would be under 4.5 px on the screen');
  const rule = /#fcSvg\.fc-far text,#fcSvg\.fc-far \.fce rect\.lb,#fcSvg\.fc-far \.fcn circle\{display:none\}#fcSvg\.fc-far \.fce path\.ln\{marker-end:none\}/;
  assert.match(flow, rule);
  assert.ok(!/fc-far[^{]*\.(hit|card)/.test(flow), 'cards and the wide click area of a line stay, so they can still be clicked');
});

test('a step of the view moves only the minimap frame; the dots are drawn again after the canvas was drawn again', () => {
  const p = page(nodes(2000));
  p.api.fcApplyView();
  assert.equal(p.writes.length, 1); assert.equal((p.writes[0].match(/<rect /g) || []).length, 2001, '2,000 dots and the frame');
  const first = {...p.frame.attrs};
  for (let i = 0; i < 20; i++) { p.FC.view.x -= 50; p.api.fcApplyView(); }
  assert.equal(p.writes.length, 1, 'panning wrote no new dots');
  assert.ok(p.frame.attrs.x > first.x, 'the frame moved right when the view moved left');
  p.FC.view.k = 2; p.api.fcApplyView();
  assert.ok(Math.abs(p.frame.attrs.width - first.width / 2) < 1e-9, 'zooming in halves the frame');
  p.FC.nodes.get('eth|0x0').x = -5000; p.FC.miniStale = true; p.api.fcApplyView();
  assert.equal(p.writes.length, 2); assert.ok(!p.FC.miniStale);
  assert.ok(Number(/data-minx="([^"]+)"/.exec(p.writes[1])[1]) < -5000, 'the new bounds include the moved address');
});

test('the frame is the same as when it was drawn with the dots', () => {
  const p = page(nodes(40));
  p.FC.view = {k: 0.5, x: 120, y: -40}; p.api.fcApplyView();
  const drawn = {...p.frame.attrs};
  p.FC.view.x += 10; p.api.fcApplyView(); p.FC.view.x -= 10; p.api.fcApplyView();
  assert.deepEqual(p.frame.attrs, drawn);
});

test('hidden addresses leave the minimap, and an empty canvas hides it', () => {
  const p = page(nodes(5));
  p.FC.hidden = new Set(['eth|0x1', 'eth|0x2']); p.api.fcApplyView();
  assert.equal((p.writes[0].match(/<rect /g) || []).length, 4);
  const empty = page([]); empty.api.fcApplyView();
  assert.deepEqual(empty.writes, ['']); assert.equal(empty.FC.miniStale, false);
});

test('every full drawing marks the minimap as out of date, and the picture export keeps the names', () => {
  assert.match(cut(flow, 'function fcRender() {', 'fcComputeHidden();'), /FC\.miniStale = true;/);
  assert.match(cut(flow, "$('fcPng').addEventListener", 'svg.setAttribute('), /svg\.classList\.remove\('fc-far'\)/);
});
