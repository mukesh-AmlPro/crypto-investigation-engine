'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { generateKeyPairSync, createHash, sign } = require('node:crypto');
const { checkReportSignature: check } = require('../report_agility.cjs');

// Ephemeral fixture matching backend/app/report_signing.py.
const { privateKey, publicKey } = generateKeyPairSync('ed25519');
const x = publicKey.export({ format: 'jwk' }).x;
const key = { public_key: x, status: 'current', algorithm: 'Ed25519',
  key_id: createHash('sha256').update(Buffer.from(x, 'base64url')).digest('hex').slice(0, 16) };
const digest = 'a'.repeat(64);
const time = '2026-12-22T00:00:00+00:00';
const block = { status: 'signed', algorithm: key.algorithm, key_id: key.key_id,
  report_id: 'case-1', content_sha256: digest, generated_at: time,
  signature: sign(null, Buffer.from(`AMLPro report v1|case-1|${digest}|${time}`), privateKey).toString('base64url') };

test('v1 survives key retirement but rejects revocation and mismatched IDs', () => {
  assert.equal(check(block, key), 'signature-valid');
  assert.equal(check(block, { ...key, status: 'retired' }), 'signature-valid');
  assert.equal(check(block, { ...key, status: 'revoked' }), 'rejected');
  assert.equal(check(block, { ...key, key_id: 'other' }), 'rejected');
});

test('algorithm changes never fall back to v1', () => {
  const changed = { ...block, algorithm: 'future' };
  assert.equal(check(changed, key), 'rejected');
  assert.equal(check(changed, { ...key, algorithm: 'future' }), 'unsupported');
});

test('tampered metadata and malformed encodings fail verification', () => {
  assert.equal(check({ ...block, content_sha256: 'b'.repeat(64) }, key), 'invalid');
  assert.equal(check({ ...block, signature: block.signature + '!' }, key), 'invalid');
  assert.equal(check(block, { ...key, public_key: 'bad' }), 'invalid');
});

test('missing data and unsigned reports produce no verification claim', () => {
  assert.equal(check(block), 'incomplete');
  for (const field of Object.keys(block)) assert.equal(check({ ...block, [field]: null }, key), 'incomplete');
  assert.equal(check({ status: 'unsigned' }, key), 'unsigned');
});
