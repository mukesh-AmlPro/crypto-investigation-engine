'use strict';
const assert = require('node:assert/strict');

async function checkAlertCase(chromium) {
  const browser = await chromium.launch();
  try {
    await checkViewport(await browser.newPage());
    await checkViewport(await browser.newPage({viewport: {width: 768, height: 1024}, hasTouch: true}), true);
  } finally {
    await browser.close();
  }
}

async function checkViewport(page, tablet = false) {
  await page.goto('http://localhost:8765/dashboard/#watchlist');
  await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL);
  await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
  await page.locator('#loginButton').click();
  await page.locator('#appShell:not(.hidden)').waitFor();

  async function open(suffix, expected) {
    const caseId = 'browser-monitor-' + suffix;
    const response = page.waitForResponse(result =>
      result.request().method() === 'GET' &&
      new URL(result.url()).pathname === '/api/v1/cases/' + caseId);
    const action = page.locator('[data-open-alert-case="' + caseId + '"]');
    if (tablet) await action.tap();
    else await action.click();
    assert.equal((await response).status(), expected);
    assert.equal(new URL(page.url()).hash, '#cases');
  }

  await open('allowed', 200);
  await page.locator('#caseDetail:not(.hidden)').getByText('Browser fixture case allowed', {exact: true}).waitFor();
  await page.goto('http://localhost:8765/dashboard/#watchlist');
  await open('denied', 404);
  await page.locator('#caseDetail').waitFor({state: 'hidden'});
}

module.exports = {checkAlertCase};
if (require.main === module) {
  checkAlertCase(require('playwright').chromium).catch(err => { console.error(err); process.exitCode = 1; });
}
