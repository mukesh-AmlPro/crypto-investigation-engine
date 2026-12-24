'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function review(value) {
  const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
  const html = read('index.html');
  const nodes = {};
  for (const id of ['osReview', 'osOffer', 'osReviewResult']) {
    assert.ok(html.includes('id="' + id + '"'));
    nodes[id] = {addEventListener(event, fn) { this[event] = fn; }};
  }
  vm.runInNewContext(read('osint.js'), {document: {
    addEventListener(event, fn) { fn(); },
    getElementById(id) { return nodes[id]; }
  }});
  nodes.osOffer.value = value;
  nodes.osReview.click();
  assert.equal(nodes.osOffer.value, '');
  const output = nodes.osReviewResult.textContent;
  nodes.osOffer.input();
  assert.equal(nodes.osReviewResult.textContent, '');
  return output;
}

test('local review explains multiple indicators without echoing input', () => {
  const result = review('Guaranteed BTC recovery! Pay an UP-FRONT\nfee and send us your seed phrase <private>');
  assert.match(result, /advance payment, request for wallet secrets, guarantee language/);
  assert.doesNotMatch(result, /private/);
});

test('individual recovery indicators and incomplete messages', () => {
  for (const phrase of ['pay first', 'share your private key', 'guaranteed']) {
    assert.match(review('Recover lost funds, ' + phrase), /Possible recovery scam/);
  }
  assert.match(review('   '), /Enter a redacted/);
  for (const message of ['Pay first', 'Account recovery guaranteed', 'Recover crypto',
    'Recover funds without upfront fees. Never share your seed phrase. No guarantees.']) {
    assert.match(review(message), /No matching.*does not establish safety/);
  }
});
