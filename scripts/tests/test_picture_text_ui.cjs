'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const file = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const page = createContext({document: {addEventListener() {}}, escapeHtml: esc, netName: n => esc(n)});
runInContext(file('picturetext.js'), page);
runInContext(file('picturetext-worker.js'), page);
const {merge, runs, linesOf, payload} = page.pictureTextParts, {linesHtml, foundHtml, request, help, TESTED} = page.pictureText, {alphabet, resize, flatten, grow, cutOut} = page.pictureTextImage;
const plain = x => JSON.parse(JSON.stringify(x)), line = (text, box) => ({box, words: text.split(' ').map(t => ({text: t}))}), bad = '<img src=x>';
const joined = lines => runs(merge(lines)).map(r => r.map(p => lines[p.line].words[p.word].text).join('+'));

test('a long code is followed into the next line, ordinary words are not', () => {
  const ordinary = [line('Hello, this is the support desk of your wallet.'), line('Please pay before 18:00 today'), line('https://secure-release.example/claim/12345678')];
  assert.deepEqual(plain(joined(ordinary)), []);
  assert.deepEqual(plain(joined([line('Send to 0x52908400098527886E0F7030069857D'), line('2E4169EE7 14:03')])), ['0x52908400098527886E0F7030069857D+2E4169EE7']);
  assert.deepEqual(plain(joined([line('TJRabPrwbZy45sbavfcjinPJC18kjpRTv8 14:07'), line('ok I will')])), ['TJRabPrwbZy45sbavfcjinPJC18kjpRTv8']);
});
test('a gap that the software saw inside a code is closed', () => {
  assert.deepEqual(plain(joined([line('5c504ed432cb51138bcf 09aa5e8a410dd4 today')])), ['5c504ed432cb51138bcf09aa5e8a410dd4']);
  assert.deepEqual(plain(joined([line('be1 ppmvaprkt78zz2c93wr0004')])), ['be1ppmvaprkt78zz2c93wr0004']);
  const near = {box: [0, 0, 300, 20], words: [{text: '1K84ep3ytD2dcAwpS6GY', confidence: 90, box: [0, 0, 200, 20]}, {text: 'Jj', confidence: 60, box: [202, 0, 20, 20]}, {text: 'and', confidence: 90, box: [230, 0, 30, 20]}]};
  assert.deepEqual(plain(joined([near])), ['1K84ep3ytD2dcAwpS6GYJj']); assert.equal(near.words[0].confidence, 60); assert.deepEqual(plain(near.words[0].box), [0, 0, 222, 20]);
});
test('lines far apart or side by side are not joined', () => {
  const code = '0x52908400098527886E0F7030069857D', rest = '2E4169EE7';
  assert.equal(joined([line(code, [10, 10, 300, 20]), line(rest, [10, 40, 90, 20])])[0], code + '+' + rest);
  assert.equal(joined([line(code, [10, 10, 300, 20]), line(rest, [10, 200, 90, 20])])[0], code);
  assert.equal(joined([line(code, [10, 10, 300, 20]), line(rest, [400, 40, 90, 20])])[0], code);
});
test('the table of the engine becomes lines, and a time that touches a code is taken off', () => {
  const row = (l, w, x, t, c = 90) => ['5', 1, 1, 1, l, w, x, 100 * l, 200, 40, c, t].join('\t');
  const got = linesOf([['1', 0].join('\t'), row(1, 1, 0, 'Pay'), row(1, 2, 220, ' '), row(2, 1, 0, 'MFbQNH9trPcDjj_09:25', 36)].join('\n'), 2);
  assert.deepEqual(plain(got.map(l => l.words.map(w => w.text))), [['Pay'], ['MFbQNH9trPcDjj', '09:25']]);
  assert.deepEqual(plain(got[0].box), [0, 50, 100, 20]); assert.equal(got[1].words[1].confidence, 36); assert.equal(Math.round(got[1].words[0].box[2]), 70);
});
test('a corrected line loses the readings of the software', () => {
  const d = {sha256: 'ab', program: 'P', lines: [{words: [{text: 'TJRabPrwbZy4SsbavfcjinPJC18kjpRTv8', readings: ['TJRabPrwbZy4SsbavfcjinPJC18kjpRTv8', 'A-B!'], confidence: 50}]}, {words: [{text: 'x'}], typed: 'TJRabPrwbZy45sbavfcjinPJC18kjpRTv8 ok'}]};
  const got = plain(payload(d));
  assert.equal(got.corrected, 1); assert.deepEqual(got.lines, ['TJRabPrwbZy4SsbavfcjinPJC18kjpRTv8', 'TJRabPrwbZy45sbavfcjinPJC18kjpRTv8 ok']);
  assert.deepEqual(got.runs[0][0].readings, ['TJRabPrwbZy4SsbavfcjinPJC18kjpRTv8', 'AB']);
  const later = plain(payload({...d, lines: [{...d.lines[0], typed: 'nothing'}, d.lines[1]]}));
  assert.deepEqual(later.runs, [[{line: 1, readings: ['TJRabPrwbZy45sbavfcjinPJC18kjpRTv8']}]]);
  assert.equal(d.lines[0].words.length, 1); // the first reading is kept as it was
});
test('the second reading uses the characters that the format has', () => {
  assert.ok(!alphabet('0x52ab').includes('g')); assert.ok(!alphabet('5c504ed432cb51138bcf').includes('z')); assert.ok(alphabet('be1qar').includes('q') && !alphabet('bc1qar').includes('A')); assert.ok(alphabet('TJRabPrw').includes('w') && !alphabet('TJRabPrw').includes('0'));
});
test('light letters on a dark bubble become dark letters on white', () => {
  const w = 96, h = 48, dark = new Uint8Array(w * h).fill(20); for (let x = 30; x < 34; x++) for (let y = 10; y < 40; y++) dark[y * w + x] = 230;
  const flat = flatten(dark, w, h); assert.ok(flat[20 * w + 31] < 30 && flat[20 * w + 80] > 240);
  const [cut, W, H] = cutOut(dark, w, h, [28, 10, 20, 30], 60, 0); assert.ok(W > 40 && H > 60 && cut.length === W * H); assert.ok(Math.min(...cut) < 30 && cut[0] === 255);
  const letters = new Uint8Array(w * h).fill(20); for (const x of [10, 14, 18, 22, 40]) for (let y = 10; y < 40; y++) letters[y * w + x] = 230;
  assert.deepEqual(plain(grow(letters, w, h, [14, 10, 6, 30], 0, w)), [10, 10, 12, 30]); assert.equal(grow(letters, w, h, [14, 10, 6, 30], 12, 20)[0], 14); // it stops at a gap and at the neighbours
  assert.equal(resize(dark, w, h, w, h), dark); assert.ok(Math.abs(resize(new Uint8Array(400).fill(77), 20, 20, 13, 31)[50] - 77) < 2);
});
const found = {candidates: [{kind: 'wallet', reference: 'TJRabPrw', networks: ['tron'], checksum: 'valid', lines: [4], read_as: 'TJRa6Prw', other_readings: []}, {kind: 'wallet', reference: bad, networks: ['a', 'b'], checksum: 'none', lines: [1, 2], read_as: null, other_readings: ['0xab']},
  {kind: 'wallet', reference: '1Boat', networks: ['bitcoin'], checksum: 'valid', lines: [0], read_as: null, other_readings: []}, {kind: 'website', reference: 'x.example', networks: [], checksum: 'none', lines: [0], read_as: null, other_readings: []}], not_listed: 2, unclear: [{lines: [3], readings: [bad, 'abc']}], note: bad};
test('each entry says what confirms it, and both spellings are shown', () => {
  const out = foundHtml({result: found, id: 'f'}), items = out.split('<li>');
  assert.doesNotMatch(out, /<img/);
  assert.match(items[1], /Suggestion/); assert.match(items[1], /<mark>6<\/mark>/); assert.match(items[1], /<mark>b<\/mark>/); assert.match(items[1], /checksum is wrong/); assert.match(items[1], /data-pic-same/);
  assert.match(items[2], /No checksum/); assert.match(items[2], /compare each character with the picture/); assert.match(items[2], /Choose network/); assert.match(items[2], /Read again as/); assert.match(items[2], /data-pic-same/);
  assert.match(items[3], /Checksum fits/); assert.doesNotMatch(items[3], /data-pic-same|Choose network/); assert.match(items[4], /Website/); assert.match(items[4], /No checksum/);
  assert.match(out, /2 more are not listed/); assert.match(out, /Not usable as read: 1/); assert.match(out, /Correct line 4/);
  assert.match(foundHtml({result: {...found, candidates: [], unclear: []}}), /A misread one is not found/);
});
test('what is added names the file, its hash, the program, the person and the line', () => {
  const d = {filename: 'chat.png', sha256: 'abc', program: 'Tesseract 4.1.1', lines: Array.from({length: 5}, (_, i) => ({words: [{text: 'line' + i}]}))};
  const [to, link] = request(d, found.candidates[0], 'tron', 'a@example.test');
  assert.equal(to, 'links'); assert.equal(link.network, 'tron');
  assert.match(link.note, /"chat.png", line 5\. File SHA-256 abc\. Text recognised by software in the browser, Tesseract 4\.1\.1, confirmed by a@example\.test\. Read as TJRa6Prw; this look-alike spelling is the only one with a valid checksum\. Line: line4/);
  assert.match(request(d, found.candidates[1], 'a', 'x')[1].note, /line 2 and 3.*no checksum.*line1 \/ line2/); assert.equal(request(d, found.candidates[3], '', 'x')[0], 'evidence');
});
test('nothing recognised is not a clean result, and hostile text stays text', () => {
  assert.match(linesHtml({id: 'f', lines: []}), /does not mean that it holds none/);
  const out = linesHtml({id: 'f', lines: [{words: [{text: bad, confidence: 40}]}, {words: [{text: 'ok', confidence: 95}]}]});
  assert.doesNotMatch(out, /<img/); assert.match(out, /tag plan">40% sure/); assert.match(out, /tag ">95% sure/); assert.match(out, /it can be sure and wrong/);
});
test('the figures on the page are the measured ones', () => {
  const d = JSON.parse(fs.readFileSync(path.join(__dirname, '../../docs/benchmarks/picture_text.json'), 'utf8')), a = d.with_checksum, b = d.without_checksum, wrong = o => Object.entries(o).filter(([k]) => /^wrong/.test(k)).reduce((n, [, v]) => n + v, 0);
  assert.deepEqual(plain(TESTED), {pictures: d.pictures, addresses: a.addresses, exact: a.exact, suggested: a['right spelling suggested'], refused: (a.refused || 0) + (a['not found'] || 0), wrong: wrong(a), codes: b.codes, codesExact: b.exact, codesWrong: wrong(b)});
  assert.match(help(), new RegExp(`Tested on ${d.pictures} made-up chat pictures`)); assert.match(help(), /stays in this browser and in the evidence store/); assert.match(help(), /makes mistakes/);
});
test('the reading needs no weaker security policy and loads only on request', () => {
  const engine = file('vendor/tesseract/tesseract-core.asm.js'), index = file('index.html');
  assert.doesNotMatch(engine, /\beval\(|new Function/); assert.match(index, /src="picturetext\.js"/); assert.doesNotMatch(index, /picturetext-worker|tesseract/);
  assert.match(fs.readFileSync(path.join(__dirname, '../../backend/app/hardening.py'), 'utf8'), /script-src 'self'; style-src/);
  const own = file('picturetext.js') + file('picturetext-worker.js'); assert.doesNotMatch(own, /https?:\/\//); assert.doesNotMatch(own, /localStorage|sessionStorage|indexedDB/);
});
