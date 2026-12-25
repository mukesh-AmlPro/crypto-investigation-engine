'use strict';
// S8.20.02: "Read text in this picture" in the real app: an uploaded chat picture is read in the browser, checked, compared and added to the case.
// The picture must never leave the page except as the file that the case already holds, and the security policy must refuse nothing.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const base = process.env.AMLPRO_LOOKUP_URL || 'http://localhost:8766', shots = process.env.AMLPRO_SHOTS;
const TRON = 'TJRabPrwbZy45sbavfcjinPJC18kjpRTv8', HASH = '5c504ed432cb51138bcf09aa5e8a410dd4a1e204ef84bfed1be16dfba1b22060';
const CHAT = `<style>body{margin:0;font:15px Arial,sans-serif;background:#0b141a;color:#e9edef}p{margin:8px;padding:8px 10px;border-radius:9px;background:#202c33;width:fit-content;max-width:78%;overflow-wrap:anywhere}</style>
  <p>Hello, this is the support desk</p><p>Pay the fee in USDT to ${TRON}</p><p>Then open https://secure-release.example/claim today</p><p>Paid: ${HASH}</p>`;

async function check(browser, viewport, theme, first) {
  const at = `${viewport.width} px, ${theme}: `, context = await browser.newContext({viewport, reducedMotion: 'reduce'}), page = await context.newPage(), refused = [], sent = [];
  page.setDefaultTimeout(120000);
  page.on('console', m => { if (/Content Security Policy/i.test(m.text())) refused.push(m.text()); });
  page.on('pageerror', x => refused.push(String(x)));
  await page.goto(base + '/dashboard/#cases');
  await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL);
  await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
  await page.keyboard.press('Enter');
  await page.locator('#appShell:not(.hidden)').waitFor();
  await page.locator('#cookieNotice button').first().click({timeout: 3000}).catch(() => {});
  if (theme === 'light') await page.evaluate(() => { document.body.classList.add('light'); });
  else await page.evaluate(() => { document.body.classList.remove('light'); });
  const painter = await (await browser.newContext({viewport: {width: 360, height: 420}, deviceScaleFactor: 3})).newPage();
  await painter.setContent(CHAT);
  const picture = await painter.screenshot();
  await painter.context().close();
  const id = await page.evaluate(async data => {
    const c = await api('/api/v1/cases', {method: 'POST', body: JSON.stringify({title: 'Fixture picture case'})}), form = new FormData();
    form.append('file', new File([Uint8Array.from(atob(data), x => x.charCodeAt(0))], 'chat.png', {type: 'image/png'}));
    await api(`/api/v1/cases/${c.id}/evidence/files`, {method: 'POST', body: form});
    await openCase(c.id);
    return c.id;
  }, picture.toString('base64'));
  const open = page.locator('[data-pic-read]');
  if (!await open.isVisible()) await page.getByRole('tab', {name: /Notes and evidence/}).first().click();
  page.on('request', q => sent.push({url: q.url(), method: q.method(), body: q.postData() || ''}));
  await open.focus();
  if (first) { // Cancel stops the worker at once
    await page.keyboard.press('Enter');
    await page.locator('[data-pic-busy] button').click();
    await page.getByText('Stopped.').waitFor();
    assert.equal(await page.locator('[data-pic-line]').count(), 0, at + 'nothing is shown after Cancel');
    await open.focus();
  }
  const started = Date.now();
  await page.keyboard.press('Enter');
  await page.locator('[data-pic-line]').first().waitFor();
  const seconds = ((Date.now() - started) / 1000).toFixed(1), lines = await page.locator('[data-pic-line]').evaluateAll(all => all.map(x => x.value));
  assert.match(lines.join(' '), /support desk/, at + 'plain text was read');
  assert.ok(await page.locator('[data-pic-line]').first().evaluate(x => x === document.activeElement), at + 'focus moves to the first line');
  assert.ok(await page.locator('[data-pic-mark]').isVisible(), at + 'the line is marked in the picture');
  // By keyboard: the hash has no checksum, so its lines are typed as they should be. This is what a person does after comparing.
  const wrong = lines.findIndex(x => /^(Paid: )?5c504/.test(x));
  if (wrong >= 0 && !lines.slice(wrong, wrong + 3).join('').replace(/Paid: /, '').includes(HASH)) {
    await page.locator(`[data-pic-line="${wrong}"]`).fill(HASH);
    for (let i = wrong + 1; i < lines.length; i++) await page.locator(`[data-pic-line="${i}"]`).fill('');
  }
  await page.locator('[data-pic-find]').focus();
  await page.keyboard.press('Enter');
  await page.locator('[data-pic-found] h4').first().waitFor();
  const found = await page.locator('.pic-found').first().innerText();
  assert.match(found, /Wallet/, at + 'the wallet is listed'); assert.match(found, /Website/, at + 'the website is listed: ' + lines.join(' | ')); assert.match(found, /No checksum/);
  const add = page.locator('li', {hasText: 'Wallet'}).filter({has: page.locator('[data-pic-add]')}).first();
  assert.equal((await add.locator('.pic-code').last().innerText()).replace(/\s/g, ''), TRON, at + 'the address with the valid checksum is offered');
  const site = page.locator('li', {hasText: 'Website'});
  await site.locator('[data-pic-add]').click();
  assert.match(await site.locator('[data-pic-added]').innerText(), /Compare it with the picture first/, at + 'nothing is added before the comparison');
  assert.ok(!sent.some(q => q.method === 'POST' && /\/(links|evidence)$/.test(q.url)), at + 'nothing was added yet');
  for (const item of [site, add]) {
    const same = item.locator('[data-pic-same]');
    if (await same.count()) { await same.focus(); await page.keyboard.press('Space'); }
    await item.locator('[data-pic-add]').focus();
    await page.keyboard.press('Enter');
    await item.getByText('Added.').waitFor();
  }
  if (shots) await page.locator('[data-ev-out]').first().screenshot({path: `${shots}/picture-text-${viewport.width}-${theme}.png`});
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  assert.ok(wide <= 0, at + 'the page is ' + wide + ' px too wide');
  const links = await page.evaluate(c => api(`/api/v1/cases/${c}/links`), id);
  assert.equal(links.items.length, 1); assert.equal(links.items[0].reference, TRON);
  assert.match(links.items[0].note, /chat\.png.*File SHA-256 [0-9a-f]{64}.*recognised by software in the browser, Tesseract .*confirmed by ci-investigator@example\.test/);
  // The picture was fetched once per reading from the case and was sent nowhere; every request stayed on this server.
  assert.ok(sent.every(q => q.url.startsWith(base) || q.url.startsWith('data:') || q.url.startsWith('blob:' + base)), at + 'all requests stay on this server: ' + sent.map(q => q.url).filter(u => !u.startsWith(base)));
  assert.ok(sent.filter(q => q.method === 'POST').every(q => q.body.length < 20000 && !/PNG|base64|iVBOR/.test(q.body)), at + 'no picture is sent');
  assert.deepEqual(refused, [], at + 'the security policy refused nothing');
  console.log(at + `read ${lines.length} lines in ${seconds} s, one wallet and one website added after comparison`);
  await context.close();
}

(async () => {
  const browser = await chromium.launch({channel: process.env.AMLPRO_CHROME_CHANNEL || undefined});
  try {
    await check(browser, {width: 1280, height: 900}, 'dark', true);
    await check(browser, {width: 360, height: 800}, 'light', false);
    await check(browser, {width: 360, height: 800}, 'dark', false);
    await check(browser, {width: 1280, height: 900}, 'light', false);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
