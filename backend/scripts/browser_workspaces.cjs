'use strict';
// S12.20.07: exercise the authenticated app, including lazy dashboard mounts.
// CI uses the disposable investigator seeded by browser-security.yml.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

const base = 'http://localhost:8765/dashboard/';
const workspaces = [
  ['overview', '#dash-overview', 'Investigation Command Centre'],
  ['flow', '#tvHead', 'Counterparties'],
  ['wallet', '#xvDash', 'Earliest funding'],
  ['safe', '#dash-safe', 'Safes by network'],
  ['watchlist', '#dash-watchlist', 'Alert activity'],
  ['screen', '#dash-screen', 'Screening outcomes'],
  ['cases', '#dash-cases', 'Case board'],
  ['assistant', '#dash-assistant', 'Common tasks'],
  ['osint', '#dash-osint', 'Domain watch activity']
];

async function renderSampleWallet(page) {
  // Use the normal render path without sending test addresses to a provider.
  await page.evaluate(() => {
    const profile = {
      network: 'bitcoin', network_name: 'Bitcoin', address: '1BoatSLRHtKNngkdXEeobR76b53LETtpyT',
      balance: {asset: 'BTC', balance: '0.12345678', tokens: []},
      counterparty_count: 0, counterparties: [], labels: [], sources: [], limitations: [],
      volumes: [{asset: 'BTC', incoming: '0.12345678', outgoing: '0', in_count: 1, out_count: 0}],
      transaction_count_in_sample: 1,
      risk: {band: 'Unverified', factors: [], overrides: []}, sanctions: {classification: 'Insufficient data'},
      exposure: {direct_sanctioned: [], direct_high_risk: []}, behaviour: {triggered_count: 0, indicators: []}
    };
    W = {profile, rows: [], page: 0, cursor: null};
    renderWallet(profile);
  });
}

async function check() {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({reducedMotion: 'reduce'});
    page.setDefaultTimeout(12000);
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    await page.goto(base + '#overview');
    await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL);
    await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
    await page.locator('#loginButton').click();
    await page.locator('#appShell:not(.hidden)').waitFor();
    const notice = page.locator('#cookieNotice button');
    if (await notice.isVisible()) await notice.click();
    for (const [route, selector, heading] of workspaces) {
      await page.goto(base + '#' + route);
      const section = page.locator('.page.active[data-page="' + route + '"]');
      await section.waitFor();
      if (route === 'wallet') await renderSampleWallet(page);
      const panel = section.locator(selector);
      await panel.getByText(heading, {exact: false}).first().waitFor();
      assert.equal(await panel.count(), 1, route + ' duplicate dashboard');
      if (route === 'overview') assert.doesNotMatch(await panel.innerText(), /Central intelligence|MBAL/i);
      if (route === 'flow') assert.equal(await panel.getByRole('tab').count(), 5);
      if (route === 'wallet') {
        assert.match(await panel.innerText(), /Unverified/i);
        await panel.locator('.ds-donut .xv-mini').waitFor();
      }
      if (route === 'overview' || route === 'watchlist') await panel.locator('.ds-donut .xv-mini').waitFor();
      if (route === 'screen') {  // the policy stands in its own part of the page (S12.21.05)
        await section.getByRole('button', {name: 'Rules and policy'}).click();
        await section.locator('#wpAuth').waitFor();
        await section.getByRole('button', {name: 'Addresses', exact: true}).click();
      }
      if (route === 'assistant') assert.equal(await panel.locator('.dash-task').count(), 5);
      if (route === 'watchlist') {
        const counts = panel.locator('.ds-day-counts summary');
        await counts.focus();
        await counts.press('Enter');
        const table = panel.getByRole('table', {name: 'Retrieved alerts by UTC date'});
        await table.waitFor();
        assert.equal(await table.locator('tbody tr').count(), 14);
      }
      for (const width of [360, 768, 1440]) {
        await page.setViewportSize({width, height: 920});
        await page.evaluate(() => document.fonts.ready.then(() => true));
        const metrics = await panel.evaluate(el => {
          const box = el.getBoundingClientRect();
          return [Math.round(box.left), Math.round(box.right), el.scrollWidth - el.clientWidth,
            document.documentElement.scrollWidth - window.innerWidth];
        });
        const [left, right, overflow, pageOverflow] = metrics;
        assert.ok(left >= -1 && right <= width + 1 && overflow <= 1 && pageOverflow <= 1,
          route + ' at ' + width + 'px: ' + metrics.join(', '));
        if (process.env.AMLPRO_QA_SCREENSHOTS) {
          await panel.screenshot({path: path.join(process.env.AMLPRO_QA_SCREENSHOTS, route + '-' + width + '.png')});
        }
      }
    }
    // Leaving a workspace must discard the document and any private tab state.
    await page.evaluate(() => {
      document.querySelector('#walletAddress').value = 'previous-account-draft';
      for (const key of ['amlpro_work_case', 'amlpro_tabs', 'amlpro_pending_search']) {
        sessionStorage.setItem(key, 'previous-account');
      }
    });
    await page.locator('#logoutButton').click();
    await page.locator('#loginForm').waitFor();
    assert.equal(page.url(), base);
    assert.equal(await page.locator('#walletAddress').inputValue(), '');
    assert.equal(await page.locator('#wsTabs [data-tab]').count(), 0);
    assert.ok(await page.evaluate(() => ['amlpro_work_case', 'amlpro_tabs', 'amlpro_pending_search']
      .every(key => sessionStorage.getItem(key) === null)));
    assert.deepEqual(errors, []);
    console.log('Command centre and all eight investigator tools passed at 360, 768 and 1440 px.');
  } finally {
    await browser.close();
  }
}

check().catch(err => { console.error(err); process.exitCode = 1; });
