'use strict';
// S12.18.07 keyboard shortcuts: decision rules, the help list and the dialog, with synthetic key events only.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const dir = join(__dirname, '../../frontend');
require(join(dir, 'shortcuts.js'));
const S = globalThis.amlproShortcuts;

const all = () => true;
const ctx = (over = {}) => ({ helpOpen: false, shellVisible: true, otherDialog: false, active: { tagName: 'BODY' }, now: 10000, canOpen: all, ...over });
const key = (k, over = {}) => ({ key: k, ctrlKey: false, altKey: false, metaKey: false, defaultPrevented: false, ...over });

test('g then a letter opens the matching page within the wait time', () => {
  const st = { g: 0 };
  assert.deepEqual(S.decide(st, key('g'), ctx()), { type: 'wait' });
  assert.deepEqual(S.decide(st, key('w'), ctx({ now: 10500 })), { type: 'go', page: 'wallet' });
  assert.equal(st.g, 0, 'sequence resets after use');
  S.decide(st, key('g'), ctx());
  assert.deepEqual(S.decide(st, key('C'), ctx({ now: 10100 })), { type: 'go', page: 'cases' }, 'Shift-held letters still work');
});

test('a late second key, an unknown letter or a hidden page does nothing', () => {
  const st = { g: 0 };
  S.decide(st, key('g'), ctx());
  assert.equal(S.decide(st, key('w'), ctx({ now: 10000 + S.WAIT_MS + 1 })), null);
  S.decide(st, key('g'), ctx());
  assert.equal(S.decide(st, key('z'), ctx({ now: 10001 })), null);
  S.decide(st, key('g'), ctx());
  assert.equal(S.decide(st, key('w'), ctx({ now: 10001, canOpen: p => p !== 'wallet' })), null);
  assert.equal(S.decide(st, key('w'), ctx()), null, 'a single letter alone never navigates');
});

test('keys are ignored while typing, with modifiers, before sign-in and under another dialog', () => {
  for (const tag of ['INPUT', 'TEXTAREA', 'SELECT']) assert.equal(S.decide({ g: 0 }, key('?'), ctx({ active: { tagName: tag } })), null, tag);
  assert.equal(S.decide({ g: 0 }, key('?'), ctx({ active: { tagName: 'DIV', isContentEditable: true } })), null);
  for (const m of ['ctrlKey', 'altKey', 'metaKey']) assert.equal(S.decide({ g: 0 }, key('g', { [m]: true }), ctx()), null, m);
  assert.equal(S.decide({ g: 0 }, key('?'), ctx({ shellVisible: false })), null);
  assert.equal(S.decide({ g: 0 }, key('?'), ctx({ otherDialog: true })), null);
  assert.equal(S.decide({ g: 0 }, key('?', { defaultPrevented: true }), ctx()), null);
  const st = { g: 10000 };
  S.decide(st, key('w'), ctx({ active: { tagName: 'INPUT' } }));
  assert.equal(st.g, 0, 'typing cancels a pending g');
});

test('? opens the list; Escape or ? closes it and nothing else acts while it is open', () => {
  assert.deepEqual(S.decide({ g: 0 }, key('?'), ctx()), { type: 'help' });
  assert.deepEqual(S.decide({ g: 0 }, key('Escape'), ctx({ helpOpen: true })), { type: 'close' });
  assert.deepEqual(S.decide({ g: 0 }, key('?'), ctx({ helpOpen: true })), { type: 'close' });
  assert.equal(S.decide({ g: 10000 }, key('w'), ctx({ helpOpen: true, now: 10001 })), null);
});

test('the list shows only pages the user can open, plus the general keys', () => {
  const r = S.rows(p => p !== 'networks');
  assert.ok(r.some(x => x[0] === 'g then w' && x[1] === 'Open Wallet intelligence'));
  assert.ok(!r.some(x => x[1].includes('Network centre')));
  assert.deepEqual(r.slice(-3).map(x => x[0]), ['/', '?', 'Esc']);
  assert.equal(new Set(S.GO.map(x => x[0])).size, S.GO.length, 'letters are unique');
  assert.ok(!S.GO.some(x => x[0] === 'g'), 'g is the prefix, never a target');
});

test('every shortcut target is a real page and menu link in the workspace', () => {
  const html = readFileSync(join(dir, 'index.html'), 'utf8');
  for (const [, page] of S.GO) {
    assert.ok(html.includes('data-page="' + page + '"'), 'page section ' + page);
    assert.ok(html.includes('href="#' + page + '"'), 'menu link ' + page);
  }
  assert.ok(html.includes('<script src="shortcuts.js" defer></script>'));
});

function fakeDoc() {
  const make = tag => ({ tagName: tag.toUpperCase(), children: [], attrs: {}, textContent: '', className: '', id: '',
    appendChild(c) { this.children.push(c); return c; }, setAttribute(k, v) { this.attrs[k] = v; } });
  return { createElement: make, createTextNode: t => ({ tagName: '#text', textContent: t, children: [] }) };
}
const text = n => (n.textContent || '') + n.children.map(text).join('');
const find = (n, tag, out = []) => { if (n.tagName === tag) out.push(n); n.children.forEach(c => find(c, tag, out)); return out; };

test('the dialog is a labelled modal with a close button and one row per shortcut', () => {
  const list = S.rows(all);
  const box = S.buildDialog(fakeDoc(), list);
  assert.equal(box.attrs.role, 'dialog');
  assert.equal(box.attrs['aria-modal'], 'true');
  assert.equal(box.attrs['aria-labelledby'], 'kbdHelpTitle');
  assert.ok(box.className.includes('hidden'), 'starts hidden');
  assert.equal(find(box, 'TR').length, list.length);
  const close = find(box, 'BUTTON')[0];
  assert.equal(close.attrs['aria-label'], 'Close keyboard shortcuts');
  assert.equal(find(find(box, 'TR')[0], 'KBD').length, 2, 'g and the letter are separate keys');
  assert.match(text(box), /Keyboard shortcuts/);
});

test('shell guide mentions the new shortcuts', () => {
  const shell = readFileSync(join(dir, 'shell.js'), 'utf8');
  assert.match(shell, /\? to list keyboard shortcuts/);
});
