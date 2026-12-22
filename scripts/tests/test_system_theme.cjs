'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/theme.js'), 'utf8');

function start(matches, saved, legacy = false) {
  let ready, change, light;
  const writes = [];
  const button = {setAttribute() {}, addEventListener(type, fn) { this[type] = fn; }};
  const media = {matches};
  if (legacy) media.addListener = fn => { change = fn; };
  else media.addEventListener = (type, fn) => {
    assert.equal(type, 'change');
    change = fn;
  };
  vm.runInNewContext(source, {
    matchMedia(query) {
      assert.equal(query, '(prefers-color-scheme: light)');
      return media;
    },
    localStorage: saved === 'blocked' ? undefined : {
      getItem: key => key === 'amlpro_theme' ? saved : null,
      setItem: (key, value) => writes.push([key, value])
    },
    document: {
      addEventListener: (_, fn) => { ready = fn; },
      querySelector: () => null,
      getElementById: () => button,
      body: {classList: {
        toggle(name, on) { if (name === 'light') light = on; },
        contains: name => name === 'light' && light
      }}
    }
  });
  ready();
  return {
    button, writes, get light() { return light; },
    update(value) { media.matches = value; change?.(media); }
  };
}

test('system changes update the theme and toggle without saving a preference', () => {
  const ui = start(true, null);
  assert.equal(ui.light, true);
  ui.update(false);
  assert.equal(ui.light, false);
  assert.equal(ui.button.title, 'Switch to light theme');
  ui.update(true);
  assert.equal(ui.light, true);
  assert.deepEqual(ui.writes, []);
  ui.button.click();
  assert.deepEqual(ui.writes, [['amlpro_theme', 'dark']]);
  ui.update(false);
  ui.update(true);
  assert.equal(ui.light, false);
});

test('saved choices override the system and invalid values follow it', () => {
  assert.equal(start(false, 'light').light, true);
  assert.equal(start(true, 'dark').light, false);
  assert.equal(start(true, 'invalid').light, true);
});

test('legacy listeners follow changes until a manual choice even with storage blocked', () => {
  const ui = start(false, 'blocked', true);
  assert.equal(ui.light, false);
  ui.update(true);
  assert.equal(ui.light, true);
  ui.button.click();
  ui.update(false);
  ui.update(true);
  assert.equal(ui.light, false);
});
