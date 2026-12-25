'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

// Two elements with one id: scripts and the keyboard reach only the first.
for (const name of fs.readdirSync(path.join(__dirname, '../../frontend')).filter(f => f.endsWith('.html'))) {
  test(`${name} uses every id once`, () => {
    const ids = [...fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8').matchAll(/\sid="([^"]*)"/g)].map(m => m[1]);
    assert.deepEqual(ids.filter((id, i) => ids.indexOf(id) !== i), []);
  });
}
