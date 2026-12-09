'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const { completeAdminSecondFactor } = require('./browser_admin_mfa.cjs');

const base = 'http://localhost:8765';
const route = base + '/api/v1/admin/development-progress';

async function signIn(page, email, password, enroll) {
  await page.goto(base + '/dashboard/');
  await page.locator('#loginEmail').fill(email);
  await page.locator('#loginPassword').fill(password);
  await page.locator('#loginButton').click();
  if (enroll) await completeAdminSecondFactor(page, password);
  await page.locator('#appShell:not(.hidden)').waitFor();
}

async function checkProgress() {
  const browser = await chromium.launch();
  try {
    const viewer = await browser.newPage();
    assert.equal((await viewer.request.get(route)).status(), 401);
    assert.equal((await viewer.request.get(route + '/view')).status(), 401);
    await signIn(viewer, process.env.AMLPRO_BROWSER_TEST_EMAIL, process.env.AMLPRO_BROWSER_TEST_PASSWORD, false);
    assert.equal((await viewer.request.get(route)).status(), 403);
    assert.equal((await viewer.request.get(route + '/view')).status(), 403);

    const admin = await browser.newPage();
    await signIn(admin, process.env.AMLPRO_BOOTSTRAP_ADMIN_EMAIL, process.env.AMLPRO_BOOTSTRAP_ADMIN_PASSWORD, true);
    const data = await admin.request.get(route);
    assert.equal(data.status(), 200);
    assert.equal(data.headers()['cache-control'], 'no-store');
    const report = await data.json();
    assert.equal(report.milestones.length, 13);
    assert.equal(report.modules.length, 8);
    assert.equal(report.sections.length, 8);

    const view = await admin.goto(route + '/view');
    assert.equal(view.status(), 200);
    assert.equal(view.headers()['cache-control'], 'no-store');
    assert.equal(view.headers()['refresh'], '300');
    await admin.getByRole('heading', {name: 'AMLPro Development Progress'}).waitFor();
    await admin.locator('summary').filter({hasText: 'Billing and zero spending · Unverified'}).waitFor();
    for (const group of ['M0 Repository audit', 'AMLPro Trace ·']) {
      const summary = admin.locator('summary').filter({hasText: group});
      const firstTask = summary.locator('..').locator('li strong').first();
      await firstTask.waitFor({state: 'hidden'});
      await summary.click();
      await firstTask.waitFor({state: 'visible'});
      await summary.click();
      await firstTask.waitFor({state: 'hidden'});
    }
  } finally {
    await browser.close();
  }
}

checkProgress().catch(err => { console.error(err); process.exitCode = 1; });
