'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const { completeAdminSecondFactor } = require('./browser_admin_mfa.cjs');

async function checkWithdrawal() {
  const base = 'http://localhost:8765';
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    await page.goto(base + '/dashboard/');
    await page.locator('#loginEmail').fill(process.env.AMLPRO_BOOTSTRAP_ADMIN_EMAIL);
    await page.locator('#loginPassword').fill(process.env.AMLPRO_BOOTSTRAP_ADMIN_PASSWORD);
    await page.locator('#loginButton').click();
    await completeAdminSecondFactor(page, process.env.AMLPRO_BOOTSTRAP_ADMIN_PASSWORD);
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
