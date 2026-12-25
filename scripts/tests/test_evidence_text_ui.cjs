'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const [html, request, checked, compared, media] = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/evidencetext.js'), 'utf8') + ';[globalThis.evidenceTextHtml, globalThis.evidenceTextRequest, globalThis.evidenceTextChecked, globalThis.evidenceCompareHtml, globalThis.evidenceMediaHtml]',
  {document: {addEventListener() {}}, escapeHtml: esc, netName: n => esc(n), addrLink: (n, a) => esc(a), txLink: (n, a) => esc(a), table: (h, r) => h.map(esc).join(' | ') + r.flat().join(' | ')});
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
  const plain = {number: 7, time_as_written: '1/2/25, 10:00', fingerprint: 'ff'};
  const [to, link] = request(base, {kind: 'wallet', reference: 'W', places: [plain]}, 'bitcoin');
  assert.equal(to, 'links'); assert.equal(link.network, 'bitcoin'); assert.match(link.note, /"chat.txt", message 7, 1\/2\/25, 10:00\. File SHA-256 ab\. Message fingerprint ff\./);
  assert.equal(request(base, {kind: 'website', reference: 'x.example', places: [plain]})[0], 'evidence');
});
test('the picture of messages names both sides and says what it leaves out', () => {
  const c = i => ({kind: 'wallet', reference: bad + i, networks: ['a'], messages: 9, places: [{...place, number: i + 1}]});
  const out = html({...base, candidates: Array.from({length: 30}, (_, i) => c(i))}, [{id: bad, name: bad}]);
  assert.equal(out.match(/<line /g).length, 24); assert.match(out, /Not everything fits/); assert.match(out, /Compare with this export/); assert.doesNotMatch(out, /<img/);
});
test('a transaction read on chain is compared with the wallets of the file', () => {
  const d = {candidates: [{kind: 'wallet', reference: '0xAB'}, {kind: 'website', reference: 'x.example'}]};
  const tx = {status: 'success', timestamp: '2025-05-12T14:03:22', from: '0xab', to: null, transfers: [], transfer_count: 0};
  assert.match(checked(d, tx), /success, 2025-05-12 14:03 UTC\. Wallets of this file in it: 0xAB\. Not screened/);
  assert.match(checked(d, {...tx, from: '0xcd', transfers: [{from_address: 'q', to_address: 'r'}], transfer_count: 5}), /No wallet of this file is in its first 1 transfers/);
});
test('compared exports and picture details keep hostile text as text', () => {
  const m = {number: 1, time_as_written: bad, sender_as_written: bad, excerpt: bad, inside_shared_part: true}, part = {count: 3, inside_shared_part: 1, messages: [m]};
  const d = {first: {filename: bad}, second: {filename: bad}, first_count: 4, second_count: 4, same: 0, changed_count: 1, changed: [{...m, first: m, second: m}], only_first: part, only_second: {count: 0, messages: []}, note: bad};
  const out = compared(d);
  assert.doesNotMatch(out, /<img/); assert.doesNotMatch(out, /Nothing matches/); assert.match(compared({...d, changed_count: 0, changed: []}), /Nothing matches/); assert.match(out, /2 more are not shown/); assert.doesNotMatch(compared({...d, same: 1}), /Nothing matches/);
  const pic = media({format: 'PNG', width: 1, height: 2, sha256: 'ab', entries: [{name: bad, value: bad}], place: {latitude: 1, longitude: 2}, not_read: [bad], note: bad,
    origin: {result: 'RESULT ' + bad, uncertain: bad, stated: [{where: bad, says: 'made by a program ' + bad}], steps: ['STEP ' + bad]}});
  assert.match(pic, /RESULT/); assert.match(pic, /made by a program/); assert.match(pic, /<details><summary>What can lower the doubt/); assert.match(pic, /STEP/);
  assert.doesNotMatch(pic, /<img/); assert.match(pic, /1, 2/); assert.match(media({format: 'PNG', width: 1, height: 2, sha256: 'ab', entries: [], place: null, not_read: [], note: ''}), /holds no camera/);
});
