'use strict';
// Shared second-factor step for browser checks that sign in as the bootstrap Super Admin.
// Several checks run against one ephemeral server in the same CI job. The first check to sign in
// enrolls MFA and stores the test-only authenticator secret in a private temporary file; later
// checks answer the MFA prompt with that secret instead of expecting enrollment again.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { createHmac } = require('node:crypto');

const SECRET_FILE = process.env.AMLPRO_BROWSER_ADMIN_TOTP_FILE || '/tmp/amlpro-browser-admin-totp';

function totp(secret, stepOffset = 0) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const bits = secret.replace(/\s/g, '').split('').map(character => {
    const value = alphabet.indexOf(character.toUpperCase());
    assert.ok(value >= 0, 'Enrollment must provide a Base32 authenticator secret');
    return value.toString(2).padStart(5, '0');
  }).join('');
  const key = Buffer.from((bits.match(/.{8}/g) || []).map(byte => Number.parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000) + stepOffset));
  const mac = createHmac('sha1', key).update(counter).digest();
  return ((mac.readUInt32BE(mac.at(-1) & 15) & 0x7fffffff) % 1000000).toString().padStart(6, '0');
}

// Call after submitting the password form. Resolves once the second factor was completed.
async function completeAdminSecondFactor(page, password) {
  const enroll = page.locator('#enrollPassword');
  const prompt = page.locator('#mfaForm:not(.hidden) #mfaCode');
  await enroll.or(prompt).first().waitFor();
  if (await enroll.isVisible()) {
    await enroll.fill(password);
    await page.locator('#enrollStart').click();
    const secretBox = page.locator('#enrollStep2:not(.hidden) #enrollSecret');
    await secretBox.waitFor();
    const secret = (await secretBox.textContent()).trim();
    await page.locator('#enrollCode').fill(totp(secret));
    await page.locator('#enrollConfirm').click();
    await page.locator('#enrollDone').click();
    fs.writeFileSync(SECRET_FILE, secret, { mode: 0o600 });
    return 'enrolled';
  }
  assert.ok(fs.existsSync(SECRET_FILE), 'Admin MFA is enrolled but no earlier check stored its test secret');
  // The enrollment or a previous sign-in may have used the current time step; the server rejects a
  // reused step but accepts the next one inside its tolerance window.
  await prompt.fill(totp(fs.readFileSync(SECRET_FILE, 'utf8').trim(), 1));
  // Six digits submit the form on their own (frontend/loginux.js). Click only if it is still waiting.
  await page.waitForTimeout(500);
  if (await page.locator('#mfaForm').isVisible() && await page.locator('#mfaButton').isEnabled()) {
    await page.locator('#mfaButton').click({ timeout: 5000 }).catch(() => {});
  }
  return 'verified';
}

module.exports = { completeAdminSecondFactor, totp };
