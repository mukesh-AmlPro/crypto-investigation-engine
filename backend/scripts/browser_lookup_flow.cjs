'use strict';
// S12.20: the main investigation path through the real forms: wallet lookup, transaction lookup, then both into a case and its report.
// Runs against browser_fixture_server.py (invented chain data, no provider). It also fails when any part of a page still says
// "Loading" or "Retrieving" after its answer arrived, which unit tests of single panels missed in December 2026.
const playwright = require('playwright');
// S12.20: AMLPRO_BROWSER_ENGINE=firefox or webkit runs the same path in Gecko or WebKit (the engine of Safari, not Safari itself).
const ENGINE = process.env.AMLPRO_BROWSER_ENGINE || 'chromium';
if (!['chromium', 'firefox', 'webkit'].includes(ENGINE)) throw new Error('AMLPRO_BROWSER_ENGINE must be chromium, firefox or webkit');
// WebKit writes a request that a reload or download cancels to its console as "cannot load ... due to access control checks", and Playwright
// reports that line as a page error although the app caught the failed request. Only that WebKit line is left out; any other error still fails.
const pageErrors = page => {
  const found = [];
  page.on('pageerror', e => { if (!(ENGINE === 'webkit' && /due to access control checks\.?$/.test(e.message))) found.push(e.message); });
  return found;
};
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

// S12.20: helpers for the paths without a mouse. Every step is a key press; focus must stay visible and never sit under the cookie notice.
async function keyboardPage(browser, viewport, route, labelsReady) {
  const at = 'keyboard, ' + viewport.width + ' px: ', context = await browser.newContext({viewport, reducedMotion: 'reduce', acceptDownloads: true}), page = await context.newPage();
  page.setDefaultTimeout(15000);
  const measure = () => page.evaluate(() => {
    const el = document.activeElement;
    if (!el || el === document.body) return null;
    const r = el.getBoundingClientRect(), style = getComputedStyle(el), notice = document.getElementById('cookieNotice')?.getBoundingClientRect();
    return {id: el.id, investigate: el.dataset.investigate || '', tx: el.dataset.tx || '', data: {...el.dataset}, tag: el.tagName, name: (el.getAttribute('aria-label') || el.labels?.[0]?.textContent || el.textContent).trim().slice(0, 40),
      ring: (style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0) || style.boxShadow !== 'none',
      where: {top: Math.round(r.top), bottom: Math.round(r.bottom), notice: notice && Math.round(notice.top), scrollY: Math.round(scrollY), page: document.documentElement.scrollHeight, window: innerHeight},
      hidden: Boolean(notice) && !el.closest('#cookieNotice') && r.bottom > notice.top + 1 && r.top < notice.bottom && r.right > notice.left && r.left < notice.right};
  });
  // WebKit scrolls a focused control into view only after the focus event, and the page lifts it above the cookie notice after that
  // scroll, so a control that looks covered is measured once more two frames and 100 ms later.
  const focused = async () => {
    const now = await measure();
    if (!now?.hidden) return now;
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 100)))));
    return measure();
  };
  const tabTo = async (wanted, limit, key = 'Tab') => {
    let last = null;
    for (let i = 0; i < limit; i++) {
      await page.keyboard.press(key);
      const now = await focused();
      if (!now) continue;
      last = now;
      assert.ok(!now.hidden, at + 'the cookie notice hides ' + (now.id || now.name) + ' ' + JSON.stringify(now.where));
      if (wanted(now)) { assert.ok(now.ring, at + 'focus is visible on ' + (now.id || now.name)); return now; }
    }
    throw new Error(at + 'not reachable within ' + limit + ' presses of ' + key + ': ' + wanted + '; focus ended on ' + JSON.stringify(last && {id: last.id, tag: last.tag, name: last.name, data: last.data}));
  };
  // A slow label catalogue must not leave the signed-in workspace with no active page.
  if (labelsReady) await page.route(/\/api\/v1\/labels\?limit=0$/, async request => {
    await labelsReady;
    await request.continue();
  });
  await page.goto(base + '/dashboard/#' + route);
  await page.locator('#loginEmail').focus();
  await page.keyboard.type(process.env.AMLPRO_BROWSER_TEST_EMAIL);
  await tabTo(f => f.id === 'loginPassword', 5);
  await page.keyboard.type(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
  await page.keyboard.press('Enter');
  await page.locator('#appShell:not(.hidden)').waitFor();
  return {at, context, page, focused, tabTo, skipToPage: async () => {
    await page.evaluate(() => document.activeElement.blur());
    await tabTo(f => f.id === 'skipToMain', 3);
    await page.keyboard.press('Enter');
    assert.equal((await focused()).id, 'mainContent', at + 'skip control moves focus to the page');
  }};
}

async function keyboardOnly(browser) {
  for (const viewport of [{width: 1440, height: 900}, {width: 360, height: 780}]) {
    let releaseLabels;
    const labelsReady = new Promise(resolve => { releaseLabels = resolve; });
    const {at, context, page, tabTo, skipToPage} = await keyboardPage(browser, viewport, 'wallet', viewport.width === 360 ? labelsReady : null);
    try {
      await page.locator('#walletNetwork option[value="bitcoin"]').waitFor({state: 'attached'});
      await skipToPage();
      await tabTo(f => f.id === 'walletAddress', 14);
    } finally { releaseLabels(); }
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

// S12.20.03: the work on a case without a mouse: open it, add a note, set the status, open an evidence file, export the report.
async function keyboardCase(browser) {
  for (const viewport of [{width: 1440, height: 900}, {width: 360, height: 780}]) {
    const {at, context, page, focused, tabTo, skipToPage} = await keyboardPage(browser, viewport, 'cases'), errors = pageErrors(page);
    const headers = {'X-CSRF-Token': (await context.cookies()).find(c => c.name === 'amlpro_csrf').value}, title = 'Keyboard case ' + viewport.width, note = 'Typed without a mouse';
    const made = await page.request.post(base + '/api/v1/cases', {headers, data: {title}});
    assert.equal(made.status(), 201);
    const api = base + '/api/v1/cases/' + (await made.json()).id, id = api.split('/').pop();
    assert.equal((await page.request.post(api + '/evidence/files', {headers, multipart: {file: {name: 'receipt.txt', mimeType: 'text/plain', buffer: Buffer.from('payment receipt')}}})).status(), 201);
    await page.reload(); await page.locator(`#dash-cases [data-dash-case="${id}"]`).waitFor();
    const press = async (what, wanted, limit, key) => { const now = await tabTo(wanted, limit, key); assert.ok(now.name, at + what + ' has a name that can be read out'); return now; };
    const answer = (method, end) => page.waitForResponse(r => r.request().method() === method && r.url().endsWith(end));

    await skipToPage();
    await press('the case', f => f.data.dashCase === id, 40);
    await page.keyboard.press('Enter');
    await page.waitForFunction(i => selectedCaseId === i && document.activeElement?.id === 'selectedCaseTitle', id);   // the list is gone, so the focus goes to the case and not to the top of the page
    await settled(page, at + 'Case');

    // Status: the first controls of the case
    await press('the status', f => f.id === 'caseStatus', 8);
    await page.keyboard.type('In progress');
    assert.equal(await page.locator('#caseStatus').inputValue(), 'in_progress', at + 'status chosen by typing');
    await press('the status button', f => f.id === 'saveCaseStatus', 3);
    let done = answer('PATCH', '/cases/' + id);
    await page.keyboard.press('Enter'); assert.equal((await done).status(), 200, at + 'status saved');
    await settled(page, at + 'Case after the status');
    assert.equal((await focused())?.id, 'saveCaseStatus', at + 'focus stays on the status button');

    // Note: the action row jumps to the field
    await press('the note action', f => f.data.caseGo === 'caseNote', 30);
    await page.keyboard.press('Enter');
    assert.equal((await focused()).id, 'caseNote', at + 'Add note goes to the field');
    assert.match((await focused()).name, /note/i, at + 'the note field has a label');
    await page.keyboard.type(note);
    await press('the note button', f => f.id === 'addCaseNote', 4);
    done = answer('POST', '/notes');
    await page.keyboard.press('Enter'); assert.equal((await done).status(), 201, at + 'note saved');
    await page.waitForFunction(t => document.getElementById('caseNotes').textContent.includes(t), note);
    await settled(page, at + 'Case after the note');
    assert.equal((await focused())?.id, 'addCaseNote', at + 'focus stays on the note button');

    // Evidence file: its record of custody opens, and the file itself can be downloaded
    await press('the evidence file', f => f.data.dl !== undefined, 60);
    let file = page.waitForEvent('download');
    const redrawn = answer('GET', '/api/v1/cases/' + id);   // after a download the case is read and drawn again
    await page.keyboard.press('Enter'); assert.equal((await file).suggestedFilename(), 'receipt.txt', at + 'the evidence file is downloaded');
    assert.equal((await redrawn).status(), 200, at + 'the case is drawn again after the download');
    await settled(page, at + 'Case after the download');
    await press('the custody record', f => f.data.custody !== undefined, 8);
    done = page.waitForResponse(r => r.url().includes('/custody'));
    await page.keyboard.press('Enter'); assert.equal((await done).status(), 200, at + 'custody record opened');

    // Report: back to the action row, then the preview and the PDF
    await press('the report action', f => f.data.caseGo === 'crPreviewBtn', 90, 'Shift+Tab');
    await page.keyboard.press('Enter');
    assert.equal((await focused()).id, 'crPreviewBtn', at + 'Create report goes to the preview');
    await page.keyboard.press('Enter');
    await page.waitForFunction(t => document.getElementById('crPreviewBody').textContent.includes(t), note);
    await press('the PDF report', f => f.id === 'crPdf', 4);
    file = page.waitForEvent('download');
    await page.keyboard.press('Enter'); assert.match((await file).suggestedFilename(), /\.pdf$/, at + 'the report is downloaded');

    const record = await (await page.request.get(api)).json();
    assert.equal(record.status, 'in_progress'); assert.ok(record.notes.some(n => n.body === note), at + 'the case holds the note');
    assert.deepEqual(errors, [], at + 'script errors');
    await context.close();
    console.log(at + 'opening a case, status, note, evidence file and report passed');
  }
}

// S12.20: a late sign-in helper must not move the already-visible fields on a single-column screen.
// Use the real dashboard markup and CSS in a disposable browser context; no account or provider is contacted.
async function mobileLoginStability(browser) {
  for (const viewport of [{width: 360, height: 780}, {width: 768, height: 1024}]) {
    const context = await browser.newContext({viewport, reducedMotion: 'reduce'});
    try {
      const page = await context.newPage();
      await page.goto(base + '/dashboard/');
      await page.locator('#loginForm:not(.hidden)').waitFor();
      await page.evaluate(() => document.fonts.ready);
      const m = await page.evaluate(() => {
        const wrap = document.querySelector('#authScreen .auth-wrap');
        const card = wrap.querySelector('.auth-card');
        const field = document.getElementById('loginEmail');
        const before = {top: field.getBoundingClientRect().top, height: card.getBoundingClientRect().height};
        const helper = document.createElement('p');
        helper.textContent = 'Delayed account-access status (test fixture)';
        helper.style.minHeight = '64px';
        card.append(helper);
        const after = {top: field.getBoundingClientRect().top, height: card.getBoundingClientRect().height};
        const align = getComputedStyle(wrap).alignSelf;
        helper.remove();
        return {before, after, align};
      });
      assert.equal(m.align, 'start', viewport.width + ' px: sign-in starts at the top of its available grid cell');
      assert.ok(m.after.height >= m.before.height + 60, 'fixture expands the card');
      assert.ok(Math.abs(m.after.top - m.before.top) <= 1, viewport.width + ' px: late sign-in content moved an existing field');
      console.log(viewport.width + ' px: sign-in field stays in place when the card grows');
    } finally { await context.close(); }
  }
}

(async () => {
  const browser = await playwright[ENGINE].launch(ENGINE === 'chromium' && process.env.AMLPRO_CHROME_CHANNEL ? {channel: process.env.AMLPRO_CHROME_CHANNEL} : {});
  console.log('engine: ' + ENGINE + ' ' + browser.version());
  try {
    for (const viewport of [{width: 1440, height: 900}, {width: 768, height: 1024}, {width: 360, height: 780}]) {
      const at = viewport.width + ' px: ';
      const context = await browser.newContext({viewport, reducedMotion: 'reduce'}), page = await context.newPage();
      page.setDefaultTimeout(15000);
      const errors = pageErrors(page);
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
    await mobileLoginStability(browser);
    await keyboardOnly(browser);
    await keyboardCase(browser);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exit(1); });
