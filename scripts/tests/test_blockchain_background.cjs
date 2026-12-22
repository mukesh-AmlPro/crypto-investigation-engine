'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const read = name => require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend', name), 'utf8');
const source = read('home.js');
const background = source.slice(source.indexOf('(function blockchainBackground()'));

function mount(supported = true) {
  const events = {}, frames = [], blocks = [], bounds = { width: 360, height: 480, left: 10, top: -50 };
  const listen = (name, fn) => { events[name] = fn; };
  const motion = { matches: false, addEventListener: listen };
  const ctx = {
    setTransform() {}, clearRect() { blocks.length = 0; },
    beginPath() {}, moveTo() {}, lineTo() {}, stroke() {},
    strokeRect() { blocks.push(this.globalAlpha); }
  };
  const canvas = {
    style: {}, classList: new Set(), getBoundingClientRect: () => bounds,
    getContext: () => supported ? ctx : null, setAttribute(key, value) { this[key] = value; }
  };
  const hero = { addEventListener: listen, prepend(node) { this.child = node; } };
  vm.runInNewContext(background, {
    document: { querySelector: selector => selector === '#home.h3sec' && hero, createElement: () => canvas },
    window: { devicePixelRatio: 3, matchMedia: () => motion, addEventListener: listen },
    requestAnimationFrame(fn) { return frames.push(fn); }
  });
  return { events, frames, blocks, bounds, motion, hero };
}

test('home mounts a decorative click-through layer and tolerates missing canvas support', () => {
  assert.match(read('home.html'), /id="home" class="hero h3sec"/);
  assert.match(read('home.html'), /#constellation\{[^}]*pointer-events:none/);
  const { hero, blocks } = mount();
  assert.equal(hero.child.id, 'constellation');
  assert.equal(hero.child['aria-hidden'], 'true');
  assert.ok(hero.child.classList.has('ready') && blocks.length > 1);
  assert.equal(mount(false).hero.child, undefined);
});

test('pointer highlights nearby blocks once per frame and resets on leave or reduced motion', () => {
  const { events, frames, blocks, motion } = mount();
  const idle = blocks.slice();
  const move = () => events.pointermove({ clientX: 118, clientY: 42 });
  move();
  move();
  assert.equal(frames.length, 1);
  frames.shift()();
  assert.ok(blocks[1] > idle[1] && blocks.at(-1) === idle.at(-1));
  events.pointerleave();
  frames.shift()();
  assert.deepEqual(blocks, idle);
  move();
  motion.matches = true;
  events.change();
  frames.shift()();
  move();
  assert.deepEqual(blocks, idle);
  assert.equal(frames.length, 0);
});

test('touch leaves scrolling alone and resize bounds the backing store', () => {
  const { events, frames, bounds, hero } = mount();
  events.pointermove({ pointerType: 'touch' });
  assert.equal(frames.length, 0);
  assert.equal(hero.child.width, 720);
  bounds.width = 3072;
  events.resize();
  frames.shift()();
  assert.equal(hero.child.width, 4096);
});
