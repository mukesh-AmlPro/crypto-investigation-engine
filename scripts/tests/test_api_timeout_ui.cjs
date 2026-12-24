const {test} = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const src = fs.readFileSync(path.join(__dirname, '../../frontend/app.js'), 'utf8');
const code = src.slice(src.indexOf('const API_LIMIT_MS'), src.indexOf('let stepUpResolver'));
const make = apiRaw => { const c = vm.createContext({apiRaw, AbortController, setTimeout: (f, ms) => setTimeout(f, ms / 4000), clearTimeout, navigator: {onLine: true}, signedInUser: null, errorText: d => d.detail});
  vm.runInContext(code, c); return c.api; };
const hangs = (p, o) => new Promise((_, no) => o.signal.addEventListener('abort', () => no(new Error('aborted'))));

test('a read that never ends stops with a reason', () => assert.rejects(make(hangs)('/x'), /did not answer in time, so nothing was loaded/));
test('a write that never ends does not claim that nothing happened', () => assert.rejects(make(hangs)('/x', {method: 'POST'}), /may still have been carried out/));
test('a body that never ends stops too', () => assert.rejects(make(async (p, o) => ({ok: true, status: 200, text: () => hangs(p, o)}))('/x'), /in time/));
test('answers and network errors stay as they were', async () => {
  assert.deepEqual({...await make(async () => ({ok: true, status: 200, text: async () => '{"a":1}'}))('/x')}, {a: 1});
  await assert.rejects(make(async () => { throw new Error('x'); })('/x'), /Could not reach AMLPro/);
});
