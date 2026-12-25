// S3.18: what is certain, what is a bound and what was not read, for each step of a path. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');

const text = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const context = createContext({esc, short: v => v});
const cut = name => text.match(new RegExp(`function ${name}\\([\\s\\S]*?\\n\\}`))[0];
runInContext(cut('pathConfidenceHtml') + cut('pathUncertaintyHtml') + ';globalThis.show = pathConfidenceHtml;', context);
const evil = '<img src=x onerror=alert(1)>', hop = {from: evil, to: evil, level: evil, reasons: [evil]};
const u = {statement: evil, legs: [{transfers: 2, certain: [evil], at_most: [evil], mixed: true, unread: [evil]}, {transfers: 0, certain: [], at_most: [], mixed: false, unread: []}, {transfers: 1, certain: [], at_most: [], mixed: false, unread: []}]};
const html = context.show({level: evil, hops: [hop], uncertainty: u}, evil);
assert.doesNotMatch(html, /<img|undefined|NaN|\[object/);
for (const word of [/What the whole path shows/, /2 transfer\(s\)/, /no transfer recorded/, /no amount known/, /at most: unknown/, /Mixed with money from others/, /Not known:/]) assert.match(html, word);
assert.doesNotMatch(context.show({level: 'Low', hops: [hop]}, 'rule'), /What the whole path shows/, 'an older saved trace has no uncertainty and shows none');
console.log('path uncertainty UI checks passed');
