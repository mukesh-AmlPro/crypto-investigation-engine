'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const read = file => readFileSync(join(__dirname, '../../frontend', file), 'utf8');
const html = read('index.html');
const app = read('app.js');

test('authentication labels remain available after typing and match visible prompts', () => {
  for (const id of ['codeEmail', 'codeValue', 'mfaCode', 'enrollPassword', 'enrollCode',
    'forgotEmail', 'suPassword2', 'vfEmail', 'vfCode', 'resetPassword', 'resetPassword2']) {
    const input = html.match(new RegExp('<input [^>]*id="' + id + '"[^>]*>'))[0];
    const prompt = input.match(/placeholder="([^"]+)"/)[1];
    const labels = [...html.matchAll(new RegExp('<label [^>]*for="' + id + '">([^<]+)</label>', 'g'))];
    assert.deepEqual(labels.map(match => match[1]), [prompt], id);
  }
});

test('email code label starts hidden and follows the field on send and reset', () => {
  assert.match(html, /<label class="auth-label hidden" id="codeValueLabel" for="codeValue">/);
  for (const action of ['add', 'remove']) {
    assert.ok(app.includes("['codeValueLabel','codeValue','codeVerify'].forEach(id=>$(id).classList." +
      action + "('hidden'))"), action);
  }
});

test('step-up input uses the active MFA or password prompt as its name', () => {
  assert.match(html, /<input [^>]*id="stepUpInput"[^>]*aria-labelledby="stepUpPrompt"/);
  assert.match(html, /<p [^>]*id="stepUpPrompt">/);
  assert.match(app, /\$\('stepUpPrompt'\).textContent=usesMfa\?'[^']*code[^']*':'[^']*password/);
});
