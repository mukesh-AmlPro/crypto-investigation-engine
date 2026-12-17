'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { EXAMPLES, safeHttpsUrl, validateExample, openExample, mount } = require('../../frontend/incident-examples.js');

test('curated incident examples have valid, unique hashes and source metadata', () => {
  assert.equal(EXAMPLES.length, 3);
  assert.equal(new Set(EXAMPLES.map(item => item.id)).size, EXAMPLES.length);
  assert.equal(new Set(EXAMPLES.map(item => item.network + ':' + item.txHash)).size, EXAMPLES.length);
  for (const item of EXAMPLES) assert.equal(validateExample(item), '');
});

test('invalid or unknown transaction hashes are rejected before navigation', () => {
  const example = { ...EXAMPLES[0], txHash: '0xnot-a-transaction' };
  assert.match(validateExample(example), /valid EVM hash/);
  let opened = false;
  assert.throws(() => openExample(example, ['ethereum'], () => { opened = true; }), /valid EVM hash/);
  assert.equal(opened, false);
});

test('well-formed but unknown incident transaction hashes are rejected', () => {
  const unknown = { ...EXAMPLES[0], id: 'unlisted-example', txHash: '0x' + 'ff'.repeat(32) };
  assert.throws(() => openExample(unknown, ['ethereum'], () => {}), /Unknown incident example or transaction hash/);
});

test('unsupported networks are rejected before navigation', () => {
  assert.throws(() => openExample(EXAMPLES[0], ['bitcoin'], () => {}), /unsupported network/);
});

test('missing provenance metadata is rejected', () => {
  assert.match(validateExample({ ...EXAMPLES[0], sourceUrl: '' }), /sourceUrl/);
  assert.match(validateExample({ ...EXAMPLES[0], sourceName: undefined }), /sourceName/);
  assert.match(validateExample({ ...EXAMPLES[0], hashSourceUrl: '' }), /hashSourceUrl/);
});

test('only HTTPS provenance and transaction links are accepted', () => {
  assert.equal(safeHttpsUrl('https://example.org/source'), true);
  assert.equal(safeHttpsUrl('javascript:alert(1)'), false);
  assert.equal(safeHttpsUrl('http://example.org/source'), false);
  assert.match(validateExample({ ...EXAMPLES[0], sourceUrl: 'javascript:alert(1)' }), /HTTPS/);
});

test('example opens the selected transaction in the existing Explorer workflow', () => {
  const opened = [];
  assert.equal(openExample(EXAMPLES[0], ['ethereum'], (...args) => opened.push(args)), true);
  assert.deepEqual(opened, [['ethereum', EXAMPLES[0].txHash]]);
});

test('examples do not attach fabricated risk scores, sanctions labels or identity attribution', () => {
  for (const item of EXAMPLES) {
    assert.equal(Object.hasOwn(item, 'risk'), false);
    assert.equal(Object.hasOwn(item, 'sanctions'), false);
    assert.equal(Object.hasOwn(item, 'attribution'), false);
  }
});

class FakeElement {
  constructor(tag) {
    this.tagName = tag;
    this.children = [];
    this.options = [];
    this.listeners = {};
    this.className = '';
    this.attributes = {};
    this.classList = { add() {} };
  }
  appendChild(child) { this.children.push(child); child.parentNode = this; return child; }
  replaceChildren(...children) { this.children = children; }
  setAttribute(key, value) { this.attributes[key] = value; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  insertAdjacentElement(_position, child) { this.children.push(child); child.parentNode = this; return child; }
  closest(selector) { return selector === '.card' ? this.card : null; }
}

test('mounted example action navigates through the existing investigateTx entry point', async () => {
  const transactionPage = new FakeElement('section');
  const form = new FakeElement('form');
  const formCard = new FakeElement('div');
  form.card = formCard;
  const networkSelect = new FakeElement('select');
  networkSelect.options = [{ value: 'ethereum' }];
  const elements = { txForm: form, txNetwork: networkSelect };
  const document = {
    querySelector: () => transactionPage,
    getElementById: id => elements[id] || null,
    createElement: tag => {
      const node = new FakeElement(tag);
      if (tag === 'button') (elements.exampleButtons || (elements.exampleButtons = [])).push(node);
      if (tag === 'div' && elements.exampleList == null) {
        // The list gets its id after creation, so register by the returned id property lazily.
        const original = Object.getOwnPropertyDescriptor(node, 'id');
        Object.defineProperty(node, 'id', { set(value) { this._id = value; elements[value] = this; }, get() { return this._id; }, configurable: true });
      }
      return node;
    }
  };
  const opened = [];
  assert.equal(mount(document, { investigateTx: (...args) => opened.push(args) }), true);
  await Promise.resolve();
  assert.ok(elements.exampleButtons && elements.exampleButtons.length === EXAMPLES.length);
  elements.exampleButtons[0].listeners.click();
  assert.deepEqual(opened, [['ethereum', EXAMPLES[0].txHash]]);
});
