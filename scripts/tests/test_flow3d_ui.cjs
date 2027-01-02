'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');
const same = (a, b) => assert.equal(JSON.stringify(a), JSON.stringify(b)); // values cross the vm realm

const source = readFileSync(join(__dirname, '../../frontend/flow3d.js'), 'utf8');
const A = 'ethereum|0xaaa', B = 'ethereum|0xbbb', C = 'ethereum|0xccc', D = 'arbitrum|0xddd', HIDDEN = 'ethereum|0xeee';
const tx = (h, f, t, extra = {}) => ({ tx_hash: h, from_address: f.split('|')[1], to_address: t.split('|')[1], net: f.split('|')[0], asset: 'ETH', amount: '1', ...extra });

function context(opts = {}) {
  const nodes = new Map([[A, { id: A, net: 'ethereum', x: 0, y: 0, address: '0xaaa' }], [B, { id: B, net: 'ethereum', x: 350, y: 0, address: '0xbbb' }],
    [C, { id: C, net: 'ethereum', x: 700, y: 84, address: '0xccc', bad: true }], [D, { id: D, net: 'arbitrum', x: 700, y: -84, address: '0xddd' }],
    [HIDDEN, { id: HIDDEN, net: 'ethereum', x: 0, y: 300, address: '0xeee' }]]);
  const transfers = opts.transfers || [tx('0x02', A, B, { timestamp: '2026-01-02' }), tx('0x01', A, B, { timestamp: '2026-01-01' }),
    tx('0x03', B, C, { timestamp: '2026-01-03', source: '=HYPERLINK("x")' }), tx('0x09', A, HIDDEN)];
  const FC = { seed: A, net: 'ethereum', nodes, visible: new Set([A, B, C, D]), links: [{ from: B, to: D, source_tx: '0x03', dest_tx: '0xd1' }] };
  const nid = (n, a) => n + '|' + a;
  const ctx = { FC, $: () => ({}), document: { addEventListener() {} }, TextEncoder, crypto: globalThis.crypto, escapeHtml: s => String(s), netName: n => n,
    fcTitle: n => n.address, fcIsBridge: () => false, fcNodeClass: n => (n.bad ? 'bad' : ''),
    tNet: t => t.net, tFrom: t => nid(t.net, t.from_address), tTo: t => nid(t.net, t.to_address), fcVisibleTx: () => transfers,
    fcEdges: () => { const m = new Map(); for (const t of transfers) { const k = nid(t.net, t.from_address) + '>' + nid(t.net, t.to_address);
      const e = m.get(k) || m.set(k, { key: k, from: nid(t.net, t.from_address), to: nid(t.net, t.to_address), txs: [] }).get(k); e.txs.push(t); } return [...m.values()]; } };
  runInNewContext(source, ctx);
  return ctx;
}

test('3D model draws only what the 2D canvas shows, with seed, risk, bridge links and network planes', () => {
  const ctx = context();
  const m = ctx.fc3dModel();
  same(m.nodes.map(n => n.id).sort(), [A, B, C, D].sort());
  assert.equal(m.nodes.find(n => n.id === A).seed, true);
  assert.equal(m.nodes.find(n => n.id === C).cls, 'bad');
  assert.ok(!m.edges.some(e => e.to === HIDDEN), 'edges to hidden addresses are not drawn');
  same(m.edges.find(e => e.key === A + '>' + B).txs, ['0x01', '0x02']);
  assert.equal(m.edges.find(e => e.key === B + '>' + C).hot, true);
  const link = m.edges.find(e => e.link);
  same([link.key, link.txs], ['link:0', ['0x03', '0xd1']]);
  same(m.networks, ['ethereum', 'arbitrum']);
});

test('evidence digest is independent of order and changes when the evidence changes', async () => {
  const one = context(), two = context({ transfers: [tx('0x03', B, C, { timestamp: '2026-01-03' }), tx('0x01', A, B), tx('0x02', A, B), tx('0x09', A, HIDDEN)] });
  const d1 = await one.fcEvidenceDigest(one.fc3dModel()), d2 = await two.fcEvidenceDigest(two.fc3dModel());
  assert.match(d1, /^[0-9a-f]{64}$/);
  assert.equal(d1, d2);
  const three = context({ transfers: [tx('0x01', A, B), tx('0x03', B, C)] });
  assert.notEqual(await three.fcEvidenceDigest(three.fc3dModel()), d1);
});

test('CSV export lists visible transfers in time order, neutralises formulas and carries the digest', () => {
  const ctx = context();
  const csv = ctx.fcTransfersCsv('ab'.repeat(32));
  const lines = csv.trim().split('\r\n');
  assert.match(lines[0], /sha256:(ab){32}/);
  assert.match(lines[2], /^# Coverage: \d+ address histories opened, \d+ of them not read to the beginning/);
  assert.equal(lines[3], 'network,tx_hash,from_address,to_address,asset,amount,timestamp,source,retrieved_at,token_contract,status');
  same(lines.slice(4).map(l => l.split(',')[1]), ['0x01', '0x02', '0x03']);
  assert.ok(!csv.includes('0x09'), 'transfers to hidden addresses are left out');
  assert.match(csv, /"'=HYPERLINK\(""x""\)"/);
  assert.equal(ctx.fcCsvCell('-1'), "'-1");
  assert.equal(ctx.fcCsvCell('a,b'), '"a,b"');
});
