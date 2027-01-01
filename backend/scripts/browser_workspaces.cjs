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
      network: 'ethereum', network_name: 'Ethereum', address: '0x' + 'ab'.repeat(20),
      balance: {asset: 'ETH', balance: '0.12345678', tokens: []},
      counterparty_count: 0, counterparties: [], labels: [], sources: [], limitations: [],
      volumes: [
        {asset: 'ETH', contract: '0x' + 'de'.repeat(20), incoming: '9999', outgoing: '0', in_count: 1, out_count: 0},
        {asset: 'ETH', incoming: '3', outgoing: '2', in_count: 1, out_count: 1},
        {asset: 'Sample', contract: '0x' + 'cd'.repeat(20), token_id: '0', incoming: '1', outgoing: '0', in_count: 1, out_count: 0},
        {asset: 'Sample', contract: '0x' + 'cd'.repeat(20), token_id: '9'.repeat(76), incoming: '1', outgoing: '0', in_count: 1, out_count: 0}
      ],
      volume_exclusions: {unsettled: 1, invalid_amount: 0, missing_identity: 1},
      transaction_count_in_sample: 7,
      risk: {band: 'Unverified', factors: [], overrides: []}, sanctions: {classification: 'Insufficient data'},
      exposure: {direct_sanctioned: [], direct_high_risk: []}, behaviour: {triggered_count: 0, indicators: []}
    };
    W = {profile, rows: [], page: 0, cursor: null};
    renderWallet(profile);
  });
}

async function checkWalletMentions(page) {
  // The workspace check runs only on the local seeded server. Never open an external source.
  const wallet = require('../app/intel/label_packs/official_fbi_bybit_2025.json').entries[0];
  const navigate = name => page.getByRole('button', {name, exact: true}).click();
  const id = await page.evaluate(async () => (await api('/api/v1/cases', {
    method: 'POST', body: JSON.stringify({title: 'TEST FIXTURE local wallet citation'})
  })).id);
  await navigate('Case evidence');
  await page.locator('#osEvCase').selectOption(id);
  await navigate('Wallet mentions');
  await page.locator('#wmNetwork').selectOption(wallet.network);
  await page.locator('#wmAddress').fill(wallet.address);
  await page.locator('#wmSubmit').click();
  await page.locator('[data-wm-cite]').waitFor();
  await page.locator('#wmMatch').selectOption('ambiguous');
  assert.equal(await page.locator('[data-wm-cite]').count(), 0);
  await page.locator('#wmMatch').selectOption('exact');
  await page.locator('#wmList summary').click();
  await page.locator('[data-wm-cite]').click();
  await page.locator('#wmCase0 select').selectOption(id);
  for (const width of [320, 768, 1440]) {
    await page.setViewportSize({width, height: 900});
    const excess = await page.locator('#osMentions').evaluate(el => el.scrollWidth - el.clientWidth);
    assert.ok(excess <= 1, 'Wallet mentions overflows at ' + width);
  }
  await page.locator('[data-wm-save]').click();
  await page.getByText('Added as unverified evidence.', {exact: true}).waitFor();
  await page.locator('[data-wm-save]').click();
  await page.getByText('Already added to this case in this search.', {exact: true}).waitFor();
  await page.locator('#wmNetwork').selectOption('polygon');
  assert.equal(await page.locator('#wmResult').innerText(), '');
  await page.locator('#wmSubmit').click();
  await page.locator('#wmStatus').filter({hasText: 'No match in the sources searched.'}).waitFor();
  await navigate('Case evidence');
  const evidence = page.locator('#osEvOut tbody tr').filter({hasText: 'osint wallet mention'});
  await evidence.first().waitFor();
  assert.equal(await evidence.count(), 1);
  assert.match(await evidence.first().innerText(), /unverified/);
  await navigate('Wallet mentions');
  await page.locator('#wmNetwork').selectOption(wallet.network);
  await page.locator('#wmSubmit').click();
  await page.locator('#wmPrivate summary').click();
  const file = page.locator('#wmFile'), consent = page.locator('#wmAuthorised');
  await file.setInputFiles({name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.from('TEST PRIVATE\n' + wallet.address)});
  assert.equal(await consent.isChecked(), false);
  await consent.check();
  await page.locator('#wmCompare').click();
  await page.locator('#wmDocResult [data-wm-cite]').waitFor();
  assert.match(await page.locator('#wmDocResult').innerText(), /line 2/);
  assert.doesNotMatch(await page.locator('#wmDocResult').innerText(), /TEST PRIVATE|fixture.txt/);
  await page.locator('#wmDocResult [data-wm-cite]').click();
  await page.locator('#wmCaseFile select').selectOption(id);
  await page.setViewportSize({width: 320, height: 900});
  assert.ok(await page.locator('#osMentions').evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await page.locator('#wmCaseFile [data-wm-save]').click();
  await page.locator('#wmCaseFile').getByText('Added as unverified evidence.', {exact: true}).waitFor();
  await file.setInputFiles([]);
  assert.equal(await consent.isChecked(), false);
  assert.equal(await page.locator('#wmDocResult').innerText(), '');
  await page.setViewportSize({width: 1440, height: 900});
  await navigate('Case evidence');
  await page.locator('#osEvOut tbody tr').filter({hasText: 'osint wallet document'}).first().waitFor();
  assert.doesNotMatch(await page.locator('#osEvOut').innerText(), /TEST PRIVATE|fixture.txt/);
  await navigate('Websites');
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
        assert.match(await panel.locator('.ds-strip').innerText(), /3 \/ 2 ETH/);
        assert.doesNotMatch(await panel.locator('.ds-strip').innerText(), /9999/);
        assert.match(await panel.locator('.xv-mini').innerText(), /#0/);
        assert.match(await panel.innerText(), /1 unsettled/);
        const volumes = await section.locator('#wVolumes').textContent();
        assert.ok(volumes.includes('#0') && volumes.includes('#' + '9'.repeat(76)));
        assert.match(volumes, /1 unsettled/);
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
    await checkWalletMentions(page);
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
    assert.equal(await page.locator('#wmAddress').inputValue(), '');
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
