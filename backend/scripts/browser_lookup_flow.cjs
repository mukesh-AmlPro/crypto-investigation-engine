'use strict';
// S12.20: the main investigation path through the real forms: wallet lookup, transaction lookup, then both into a case and its report.
// Runs against browser_fixture_server.py (invented chain data, no provider). It also fails when any part of a page still says
// "Loading" or "Retrieving" after its answer arrived, which unit tests of single panels missed in December 2026.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const base = process.env.AMLPRO_LOOKUP_URL || 'http://localhost:8766';
const WALLET = '1FixtureWa11etxxxxxxxxxxxxxxxxxxxx', SCAM = '1FixtureScamxxxxxxxxxxxxxxxxxxxxxx', TX = 'b2'.repeat(32), UNKNOWN = '99'.repeat(32);

const waitingText = page => page.evaluate(() => {
  const found = [], walk = document.createTreeWalker(document.querySelector('.page.active'), NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const el = walk.currentNode.parentElement, text = walk.currentNode.textContent.trim();
    // Closed <details> count too: their content must be ready when somebody opens them.
    if (/^(Loading|Retrieving)\b/.test(text) && !el.closest('.hidden,[hidden],script,template')) found.push(text.slice(0, 80));
  }
  return found;
});
async function settled(page, where) {
  const end = Date.now() + 8000;
  let left = await waitingText(page);
  while (left.length && Date.now() < end) { await page.waitForTimeout(250); left = await waitingText(page); }
  assert.deepEqual(left, [], where + ' still waits for something after its answer arrived');
}

async function keyboardOnly(browser) {
  // S12.20: the same path without a mouse. Every step below is a key press; focus must stay visible and never sit under the cookie notice.
  for (const viewport of [{width: 1440, height: 900}, {width: 360, height: 780}]) {
    const at = 'keyboard, ' + viewport.width + ' px: ', context = await browser.newContext({viewport, reducedMotion: 'reduce'}), page = await context.newPage();
    page.setDefaultTimeout(15000);
    const focused = () => page.evaluate(() => {
      const el = document.activeElement;
      if (!el || el === document.body) return null;
      const r = el.getBoundingClientRect(), style = getComputedStyle(el), notice = document.getElementById('cookieNotice')?.getBoundingClientRect();
      return {id: el.id, investigate: el.dataset.investigate || '', tx: el.dataset.tx || '', tag: el.tagName, name: (el.getAttribute('aria-label') || el.textContent).trim().slice(0, 40),
        ring: (style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0) || style.boxShadow !== 'none',
        hidden: Boolean(notice) && !el.closest('#cookieNotice') && r.bottom > notice.top + 1 && r.top < notice.bottom && r.right > notice.left && r.left < notice.right};
    });
    const tabTo = async (wanted, limit) => {
      for (let i = 0; i < limit; i++) {
        await page.keyboard.press('Tab');
        const now = await focused();
        if (!now) continue;
        assert.ok(!now.hidden, at + 'the cookie notice hides ' + (now.id || now.name));
        if (wanted(now)) { assert.ok(now.ring, at + 'focus is visible on ' + (now.id || now.name)); return now; }
      }
      throw new Error(at + 'not reachable within ' + limit + ' Tab presses: ' + wanted);
    };
    await page.goto(base + '/dashboard/#wallet');
    await page.locator('#loginEmail').focus();
    await page.keyboard.type(process.env.AMLPRO_BROWSER_TEST_EMAIL);
    await tabTo(f => f.id === 'loginPassword', 5);
    await page.keyboard.type(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
    await page.keyboard.press('Enter');
    await page.locator('#appShell:not(.hidden)').waitFor();
    await page.locator('#walletNetwork option[value="bitcoin"]').waitFor({state: 'attached'});
    await page.evaluate(() => document.activeElement.blur());
    await tabTo(f => f.id === 'skipToMain', 3);
    await page.keyboard.press('Enter');
    assert.equal((await focused()).id, 'mainContent', at + 'skip control moves focus to the page');
    await tabTo(f => f.id === 'walletAddress', 14);
    await page.keyboard.type(WALLET);
    await tabTo(f => f.id === 'walletNetwork', 3);
    await page.keyboard.type('Bitcoin');
    assert.equal(await page.locator('#walletNetwork').inputValue(), 'bitcoin');
    await tabTo(f => f.id === 'walletGo', 4);
    await page.keyboard.press('Enter');
    await page.locator('#walletResult:not(.hidden)').waitFor();
    await settled(page, at + 'Wallet page');
    await tabTo(f => f.investigate && f.investigate !== WALLET, 80);  // a counterparty
    await tabTo(f => f.tx === TX, 200);
    await page.keyboard.press('Enter');
    await page.waitForFunction(h => document.getElementById('txDrawer')?.textContent.includes(h) || document.getElementById('txId').textContent === h, TX);
    await context.close();
    console.log(at + 'sign-in, wallet lookup and opening a transaction passed');
  }
}

(async () => {
  const browser = await chromium.launch(process.env.AMLPRO_CHROME_CHANNEL ? {channel: process.env.AMLPRO_CHROME_CHANNEL} : {});
  try {
    for (const viewport of [{width: 1440, height: 900}, {width: 768, height: 1024}, {width: 360, height: 780}]) {
      const at = viewport.width + ' px: ';
      const context = await browser.newContext({viewport, reducedMotion: 'reduce'}), page = await context.newPage();
      page.setDefaultTimeout(15000);
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      const text = sel => page.locator(sel).innerText();
      const fits = async where => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), at + where + ' is wider than the screen');
      const open = async name => { await page.evaluate(n => { location.hash = '#' + n; }, name); await page.locator(`.page.active[data-page="${name}"]`).waitFor(); };

      await page.goto(base + '/dashboard/#wallet');
      await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL);
      await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
      await page.locator('#loginButton').click();
      await page.locator('#appShell:not(.hidden)').waitFor();
      const notice = page.locator('#cookieNotice button');
      if (await notice.isVisible()) await notice.click();
      const csrf = (await context.cookies()).find(c => c.name === 'amlpro_csrf');
      const made = await page.request.post(base + '/api/v1/cases', {headers: {'X-CSRF-Token': csrf.value}, data: {title: 'Lookup path ' + viewport.width}});
      assert.equal(made.status(), 201);
      const {id} = await made.json();
      await open('cases'); await page.evaluate(i => openCase(i), id);

      // Wallet
      await open('wallet');
      await page.locator('#walletNetwork option[value="bitcoin"]').waitFor({state: 'attached'});
      await page.locator('#walletNetwork').selectOption('bitcoin');
      await page.locator('#walletAddress').fill(WALLET);
      await page.locator('#walletGo').click();
      await page.locator('#walletResult:not(.hidden)').waitFor();
      await settled(page, at + 'Wallet page');
      assert.match(await text('#walletResult'), /1\.75/, at + 'balance is shown');
      assert.match(await text('#wAssistantEvidenceGaps'), /Evidence gaps and next steps/, at + 'evidence gaps are shown');
      await fits('Wallet page');
      const saved = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/evidence'));
      await page.locator('#wCase').click();
      assert.equal((await saved).status(), 201, at + 'wallet joins the case');

      // Transaction with a labelled receiver, then one whose transfers are unknown
      await open('transaction');
      const look = async hash => {
        await page.locator('#txNetwork').selectOption('bitcoin'); await page.locator('#txHash').fill(hash);
        const answer = page.waitForResponse(r => r.url().includes('/intel/tx/bitcoin/' + hash) && r.request().method() === 'GET');
        await page.locator('#txLookup').click(); assert.equal((await answer).status(), 200);
        await page.waitForFunction(h => document.getElementById('txId').textContent === h, hash);
        await settled(page, at + 'Transaction page');
      };
      await look(TX);
      assert.equal(await text('#txRiskBadge'), 'Risk: High', at + 'labelled receiver');
      assert.match(await text('#txChecks'), /Scam wallet \(TEST FIXTURE\)/);
      assert.ok((await text('#txTransfers')).includes('0.5') && SCAM);
      await fits('Transaction page');
      const linked = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/evidence'));
      await page.locator('#txToCase').click();
      assert.equal((await linked).status(), 201, at + 'transaction joins the case');
      await look(UNKNOWN);
      assert.equal(await text('#txRiskBadge'), 'Insufficient data', at + 'unknown transfers never read as low risk');

      // The case and its report hold both
      const report = await page.request.get(base + '/api/v1/cases/' + id + '/report?format=json');
      assert.equal(report.status(), 200);
      const body = await report.text();
      assert.ok(body.includes(WALLET) && body.includes(TX), at + 'the report holds the wallet and the transaction');
      await open('cases'); await page.evaluate(i => openCase(i), id);
      await page.locator('.page.active').getByText(WALLET, {exact: false}).first().waitFor({state: 'attached'});
      await settled(page, at + 'Cases page');
      await fits('Cases page');
      assert.deepEqual(errors, [], at + 'script errors');
      await context.close();
      console.log(at + 'wallet, transaction, case and report passed');
    }
    await keyboardOnly(browser);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exit(1); });
