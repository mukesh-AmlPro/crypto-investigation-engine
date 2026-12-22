'use strict';

// S1.17.01 offline prototype. Supply a trusted published key separately.
// Checks only the signed metadata, never report contents or issuance history.
const { createHash, createPublicKey, verify } = require('node:crypto');

// Each future profile must define its own message domain and key format.
const profiles = new Map([
  ['Ed25519', (block, key) => {
    const raw = Buffer.from(key.public_key, 'base64url');
    const sig = Buffer.from(block.signature, 'base64url');
    if (raw.length !== 32 || raw.toString('base64url') !== key.public_key ||
        sig.length !== 64 || sig.toString('base64url') !== block.signature ||
        createHash('sha256').update(raw).digest('hex').slice(0, 16) !== key.key_id) return false;
    const publicKey = createPublicKey({
      format: 'jwk', key: { kty: 'OKP', crv: 'Ed25519', x: key.public_key },
    });
    const message = ['AMLPro report v1', block.report_id, block.content_sha256, block.generated_at].join('|');
    return verify(null, Buffer.from(message), publicKey, sig);
  }],
]);

function checkReportSignature(block, key) {
  if (block?.status === 'unsigned') return 'unsigned';
  if (![block?.status, block?.algorithm, block?.key_id, block?.signature, block?.report_id,
        block?.content_sha256, block?.generated_at, key?.algorithm, key?.key_id, key?.status,
        key?.public_key].every(value => typeof value === 'string' && value.trim())) return 'incomplete';
  if (block.status !== 'signed' || !['current', 'retired'].includes(key.status) ||
      block.key_id !== key.key_id || block.algorithm !== key.algorithm) return 'rejected';
  const check = profiles.get(key.algorithm);
  if (!check) return 'unsupported';
  if (!/^[a-f0-9]{64}$/i.test(block.content_sha256) || block.report_id.includes('|') ||
      block.generated_at.includes('|')) return 'invalid';
  return check(block, key) ? 'signature-valid' : 'invalid';
}

module.exports = { checkReportSignature };
