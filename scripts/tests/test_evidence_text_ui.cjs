'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const [html, request] = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/evidencetext.js'), 'utf8') + ';[globalThis.evidenceTextHtml, globalThis.evidenceTextRequest]',
  {document: {addEventListener() {}}, escapeHtml: esc, netName: n => esc(n), addrLink: (n, a) => esc(a), txLink: (n, a) => esc(a), table: (h, r) => r.flat().join(' | ')});
const bad = '<img src=x>', place = {number: 7, time_as_written: bad, sender_as_written: bad, excerpt: bad};
const base = {format: 'whatsapp', filename: 'chat.txt', messages_read: 3, message_count: 9, sha256: 'ab', candidates: [], mentions_not_listed: 0, note: bad};
test('nothing found is not a clean result', () => {
  const out = html(base);
  assert.match(out, /has 9 messages; the rest was not read/); assert.match(out, /only in a picture is not found/);
});
test('hostile text stays text and an unclear network must be chosen', () => {
  const out = html({...base, mentions_not_listed: 4, candidates: [{kind: 'wallet', reference: bad, networks: ['a', 'b'], messages: 8, places: [place]}, {kind: 'website', reference: 'x.example', networks: [], messages: 1, places: [place]}]});
  assert.doesNotMatch(out, /<img/); assert.match(out, /Choose network/); assert.match(out, /and 7 more/); assert.match(out, /4 later mentions/); assert.match(out, /Message 7/);
});
test('what is added names the file and message', () => {
  const plain = {number: 7, time_as_written: '1/2/25, 10:00'};
  const [to, link] = request(base, {kind: 'wallet', reference: 'W', places: [plain]}, 'bitcoin');
  assert.equal(to, 'links'); assert.equal(link.network, 'bitcoin'); assert.match(link.note, /"chat.txt", message 7, 1\/2\/25, 10:00\. File SHA-256 ab/);
  assert.equal(request(base, {kind: 'website', reference: 'x.example', places: [plain]})[0], 'evidence');
});
