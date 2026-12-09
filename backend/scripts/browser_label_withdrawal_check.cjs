'use strict';
const assert = require('node:assert/strict');
const { createHmac } = require('node:crypto');
const { chromium } = require('playwright');

function enrollmentCode(secret) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const bits = secret.replace(/\s/g, '').split('').map(character => {
    const value = alphabet.indexOf(character.toUpperCase());
    assert.ok(value >= 0, 'Enrollment must provide a Base32 authenticator secret');
    return value.toString(2).padStart(5, '0');
  }).join('');
  const key = Buffer.from((bits.match(/.{8}/g) || []).map(byte => Number.parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const mac = createHmac('sha1', key).update(counter).digest();
  return ((mac.readUInt32BE(mac.at(-1) & 15) & 0x7fffffff) % 1000000).toString().padStart(6, '0');
}

async function checkWithdrawal() {
  const base = 'http://localhost:8765';
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    await page.goto(base + '/dashboard/');
    await page.locator('#loginEmail').fill(process.env.AMLPRO_BOOTSTRAP_ADMIN_EMAIL);
    await page.locator('#loginPassword').fill(process.env.AMLPRO_BOOTSTRAP_ADMIN_PASSWORD);
    await page.locator('#loginButton').click();
    await page.locator('#enrollPassword').fill(process.env.AMLPRO_BOOTSTRAP_ADMIN_PASSWORD);
    await page.locator('#enrollStart').click();
    const secret = page.locator('#enrollStep2:not(.hidden) #enrollSecret');
    await secret.waitFor();
    await page.locator('#enrollCode').fill(enrollmentCode(await secret.textContent()));
    await page.locator('#enrollConfirm').click();
    await page.locator('#enrollDone').click();
    await page.locator('#appShell:not(.hidden)').waitFor();
    const csrf = (await page.context().cookies()).find(cookie => cookie.name === 'amlpro_csrf');
    assert.ok(csrf, 'Admin login must establish a CSRF cookie');
    const label = 'Browser fixture for disputed attribution';
    const created = await page.request.post(base + '/api/v1/labels', {
      headers: {'X-CSRF-Token': csrf.value},
      data: {network: 'ethereum', address: '0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed',
        label, category: 'scam', classification: 'INDEPENDENTLY VERIFIED',
        source: 'BROWSER TEST FIXTURE', evidence_reference: 'Synthetic QA record'}
    });
    assert.ok(created.ok(), 'Admin must be able to create an approved label fixture');
    const record = await created.json();
    assert.equal(record.review_status, 'approved');
    await page.goto(base + '/dashboard/#labels');
    await page.locator('#lbQuery').fill(label);
    await page.locator('#lbSearchForm button[type="submit"]').click();
    await page.locator('[data-lbhist="' + record.id + '"]').click();
    const reason = 'The fixture publisher corrected its attribution';
    const panel = page.locator('#lbHistory');
    await panel.getByLabel('Reason for withdrawing this label').fill(reason);
    const review = page.waitForResponse(response =>
      response.request().method() === 'POST' &&
      new URL(response.url()).pathname === '/api/v1/labels/records/' + record.id + '/review');
    await panel.getByRole('button', {name: 'Withdraw label'}).click();
    assert.ok((await review).ok(), 'Withdrawal through the browser must succeed');
    await panel.getByText(reason, {exact: true}).waitFor();
    await panel.getByRole('button', {name: 'Withdraw label'}).waitFor({state: 'detached'});
  } finally {
    await browser.close();
  }
}

checkWithdrawal().catch(err => { console.error(err); process.exitCode = 1; });
