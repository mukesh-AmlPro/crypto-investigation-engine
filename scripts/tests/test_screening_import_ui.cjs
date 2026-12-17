'use strict';
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/screening-import.js'), 'utf8');

function form() {
  const addresses = { value: 'pasted-address', after() {} };
  const status = {};
  const input = { addEventListener(_name, handler) { this.change = handler; } };
  const elements = { scAddrs: addresses, scImportStatus: status, scImportFile: input };
  runInNewContext(source, { document: { getElementById: id => elements[id], createElement: () => ({}) } });
  return {
    addresses, status, input,
    async import(text) {
      this.input.files = [{ size: Buffer.byteLength(text), text: async () => text }];
      await this.input.change();
    },
  };
}

test('imports just the address column of a quoted export and leaves screening manual', async () => {
  const page = form();
  await page.import('\uFEFF"network","address","notes"\r\n"bitcoin","first","line 1, ""quoted""\nline 2"\r\n' +
    '"tron","second","note"\r\n"bitcoin","first","repeated"\r\n');
  assert.equal(page.addresses.value, 'first\nsecond');
  assert.match(page.status.textContent, /2 unique addresses/);
  assert.match(page.status.textContent, /Review the list before screening/);
});

test('rejects malformed or ambiguous CSV and keeps pasted data', async () => {
  for (const csv of ['network\nbitcoin', 'address,address\na,b', 'address\n"two words"', 'address\n"unclosed']) {
    const page = form();
    await page.import(csv);
    assert.equal(page.addresses.value, 'pasted-address');
    assert.match(page.status.textContent, /Import failed/);
  }
});

test('enforces the file limit before reading and the screening batch size before replacing a list', async () => {
  const page = form();
  page.input.files = [{ size: 128 * 1024 + 1, text: async () => { throw new Error('must not read'); } }];
  await page.input.change();
  assert.match(page.status.textContent, /128 KB/);
  await page.import('address\n' + Array.from({ length: 201 }, (_, number) => 'wallet' + number).join('\n'));
  assert.match(page.status.textContent, /200 addresses/);
  assert.equal(page.addresses.value, 'pasted-address');
});

test('a slow older file cannot overwrite a newer selection', async () => {
  const page = form();
  let finish;
  page.input.files = [{ size: 20, text: () => new Promise(resolve => { finish = resolve; }) }];
  const stillReading = page.input.change();
  await page.import('address\nnew-value');
  finish('address\nold-value');
  await stillReading;
  assert.equal(page.addresses.value, 'new-value');
});
