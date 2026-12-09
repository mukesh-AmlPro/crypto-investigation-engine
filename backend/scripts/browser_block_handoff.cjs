'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function checkBlockHandoff() {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const hash = '0x' + 'ab'.repeat(32);
    await page.route('**/api/v1/chains/ethereum/block/8', route => route.fulfill({json: {
      network: 'ethereum', height: 8, block_hash: '0x' + 'cd'.repeat(32),
      transaction_count: 30, transaction_hashes: [hash], source: 'Browser fixture',
      retrieved_at: '2026-12-09T00:00:00Z', coverage_note: 'Finality is unverified'
    }}));
    await page.route('**/api/v1/intel/tx/ethereum/' + hash, route => route.fulfill({json: {
      network: 'ethereum', tx_hash: hash, block: 8, status: 'success',
      risk: {band: 'Unverified'}, transfers: [], parties: [], source: 'Browser fixture'
    }}));

    await page.goto('http://localhost:8765/dashboard/#utilities');
    await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL);
    await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
    await page.locator('#loginButton').click();
    await page.locator('#appShell:not(.hidden)').waitFor();
    await page.locator('#utBlockNet').selectOption('ethereum');
    await page.locator('#utBlockHeight').fill('8');
    await page.getByRole('button', {name: 'Look up block'}).click();
    await page.getByText('Showing 1 of 30 transactions.', {exact: false}).waitFor();
    const loaded = page.waitForRequest(request =>
      new URL(request.url()).pathname === '/api/v1/intel/tx/ethereum/' + hash);
    await page.getByRole('button', {name: hash, exact: true}).click();
    await loaded;
    await page.waitForTimeout(100);
    const navigation = await page.evaluate(() => ({hash: location.hash,
      transactionPage: document.querySelector('.page[data-page="transaction"]')?.className || null,
      txHash: document.querySelector('#txHash')?.value || null,
      txResultVisible: !!document.querySelector('#txResult:not(.hidden)')}));
    console.log('Block handoff state:', JSON.stringify(navigation));
    assert.equal(navigation.hash, '#transaction');
    assert.equal(await page.locator('#txNetwork').inputValue(), 'ethereum');
    await page.locator('#txResult:not(.hidden)').getByText(hash, {exact: true}).waitFor();
  } finally {
    await browser.close();
  }
}

checkBlockHandoff().catch(err => { console.error(err); process.exitCode = 1; });
