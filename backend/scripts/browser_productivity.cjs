'use strict';
// S13.11.01: what four standard tasks ask of the product itself, with invented chain data: clicks, fields, typed characters, scrolling and waiting time.
// This is a measurement of the software and not a study with people (that is S13.11): a script knows where everything is, never hesitates and reads nothing.
//   node browser_productivity.cjs                      print the values
//   node browser_productivity.cjs --write FILE         also store them, with the commit and the state of the computer
//   node browser_productivity.cjs --compare FILE       show stored values beside the new ones; fails when a task needs more clicks or fields than stored
// The same script runs against an older version of the app, because it only uses element ids that both have. An element behind a tab costs the click on that tab.
const fs = require('node:fs'), {execSync} = require('node:child_process');
const base = process.env.AMLPRO_LOOKUP_URL || 'http://localhost:8766', RUNS = Number(process.env.AMLPRO_PRODUCTIVITY_RUNS || 5);
const WALLET = '1FixtureWa11etxxxxxxxxxxxxxxxxxxxx', VIEW = {width: 1440, height: 900};
const COUNTS = ['clicks', 'fields', 'characters', 'screens_scrolled'], middle = list => list.slice().sort((a, b) => a - b)[Math.floor(list.length / 2)];
// More clicks or fields than before is a step back; the other values are shown and never judged, because time depends on the computer.
const worse = (before, now) => Object.keys(now).flatMap(t => ['clicks', 'fields'].filter(k => before[t] && now[t][k] > before[t][k]).map(k => `${t}: ${now[t][k]} ${k}, before ${before[t][k]}`));

function hand(page) {
  const n = {clicks: 0, fields: 0, characters: 0, screens_scrolled: 0, wait_ms: 0};
  // Bring the element into view as a person would: open its tab, then scroll.
  const reach = async sel => {
    const tab = await page.evaluate(s => { const el = document.querySelector(s), off = el && el.closest('.pt-off'); return off ? off.dataset.pt.split(':') : null; }, sel);
    if (tab) { const button = `[data-pt-nav="${tab[0]}"] [data-pt-tab="${tab[1]}"]`; await reach(button); await page.locator(button).click(); n.clicks++; }
    n.screens_scrolled += await page.evaluate(s => { const el = document.querySelector(s), r = el.getBoundingClientRect(), top = 80, move = r.top < top ? r.top - top : r.bottom > innerHeight ? r.bottom - innerHeight : 0; scrollBy(0, move); return Math.abs(move) / innerHeight; }, sel);
  };
  return {n,
    async click(sel, ready, arg) { await reach(sel); const at = Date.now(); await page.locator(sel).first().click(); n.clicks++; if (ready) { await page.waitForFunction(ready, arg, {polling: 50}); n.wait_ms += Date.now() - at; } },
    async type(sel, text) { await reach(sel); await page.locator(sel).fill(text); n.fields++; n.characters += text.length; },
    async choose(sel, value) { await reach(sel); await page.locator(sel).selectOption(value); n.fields++; }};
}

async function run(browser) {
  const context = await browser.newContext({viewport: VIEW, reducedMotion: 'reduce', acceptDownloads: true}), page = await context.newPage(), out = {};
  page.setDefaultTimeout(30000);
  await page.addInitScript(() => localStorage.setItem('amlpro_cookie_notice_seen', '1'));
  await page.goto(base + '/dashboard/#overview');
  await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL); await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD); await page.locator('#loginButton').click();
  await page.locator('#appShell:not(.hidden)').waitFor(); await page.waitForLoadState('networkidle');
  const csrf = (await context.cookies()).find(c => c.name === 'amlpro_csrf').value;
  const made = await (await page.request.post(base + '/api/v1/cases', {headers: {'X-CSRF-Token': csrf}, data: {title: 'Benchmark case', network: 'bitcoin', subject_address: WALLET}})).json();
  await page.evaluate(id => { location.hash = '#cases'; return openCase(id); }, made.id); await page.evaluate(() => { location.hash = '#overview'; scrollTo(0, 0); }); await page.waitForLoadState('networkidle');
  const task = async (name, work) => { const h = hand(page); await work(h); out[name] = h.n; await page.waitForLoadState('networkidle'); };
  const nav = name => `.nav a[href="#${name}"]`, shown = n => document.querySelector('.page.active').dataset.page === n;

  await task('look up a wallet', async h => {
    await h.click(nav('wallet'), shown, 'wallet'); await h.type('#walletAddress', WALLET); await h.choose('#walletNetwork', 'bitcoin');
    await h.click('#walletGo', () => !document.getElementById('walletResult').classList.contains('hidden') && document.getElementById('wRisk').textContent.trim().length > 20);
  });
  await task('save the wallet to the open case', async h => {
    const saved = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/evidence')), at = Date.now(); await h.click('#wCase'); await saved; h.n.wait_ms += Date.now() - at;
  });
  await task('trace its funds', async h => {
    const carry = '#handoffBar:not(.hidden) [data-handoff="Trace"]';   // the bar takes the wallet along, where the version has it
    // The bar and the filled form arrive a moment after the result; a fast machine looked too early. A person would see them, so wait before typing.
    await page.locator(carry).first().waitFor({timeout: 5000}).catch(() => {});
    if (await page.locator(carry).count()) await h.click(carry, shown, 'graph'); else await h.click(nav('graph'), shown, 'graph');
    await page.waitForFunction(w => document.getElementById('trSeed').value === w, WALLET, {timeout: 5000}).catch(() => {});
    if (await page.locator('#trSeed').inputValue() !== WALLET) { await h.type('#trSeed', WALLET); await h.choose('#trNetwork', 'bitcoin'); }
    await h.click('#traceForm button[type="submit"]', () => document.querySelectorAll('#graphWrap .gnode').length > 1);
  });
  await task('open the case and download its report', async h => {
    await h.click(nav('cases'), shown, 'cases');
    const listed = `[data-dash-case="${made.id}"]`;
    if (await page.locator('#caseDetail').evaluate(el => el.classList.contains('hidden') || el.classList.contains('pt-off'))) { await page.locator(listed).first().waitFor({state: 'attached'}); await h.click(`#dash-cases ${listed}`, id => selectedCaseId === id && !document.getElementById('caseDetail').classList.contains('hidden'), made.id); }
    const file = page.waitForEvent('download'), at = Date.now(); await h.click(await page.locator('#caseActions [data-case-pdf]').count() ? '#caseActions [data-case-pdf]' : '#crPdf'); await file; h.n.wait_ms += Date.now() - at;
  });
  await context.close(); return out;
}

async function main(argv) {
  const at = flag => argv.includes(flag) ? argv[argv.indexOf(flag) + 1] : null, before = at('--compare') && JSON.parse(fs.readFileSync(at('--compare'), 'utf8')).tasks;
  const browser = await require('playwright').chromium.launch(process.env.AMLPRO_CHROME_CHANNEL ? {channel: process.env.AMLPRO_CHROME_CHANNEL} : {}), runs = [];
  let version; try { await run(browser); for (let i = 0; i < RUNS; i++) runs.push(await run(browser)); version = browser.version(); } finally { await browser.close(); }   // the first round only warms up
  const tasks = Object.fromEntries(Object.keys(runs[0]).map(t => [t, {...Object.fromEntries(COUNTS.map(k => [k, +middle(runs.map(r => r[t][k])).toFixed(1)])), wait_seconds: +(middle(runs.map(r => r[t].wait_ms)) / 1000).toFixed(2), wait_range: [Math.min, Math.max].map(f => +(f(...runs.map(r => r[t].wait_ms)) / 1000).toFixed(2))}]));
  console.table(tasks);
  const commit = process.env.AMLPRO_MEASURED_COMMIT || execSync('git rev-parse --short=10 HEAD', {cwd: __dirname}).toString().trim();
  if (at('--write')) fs.writeFileSync(at('--write'), JSON.stringify({what: 'Clicks, fields, scrolling and waiting time of the product for four standard tasks with invented chain data. No people took part.', commit, date: new Date().toISOString().slice(0, 10), runs: RUNS, browser: 'Chrome ' + version, viewport: VIEW, load_average: +require('node:os').loadavg()[0].toFixed(1), tasks}, null, 1) + '\n');
  if (before) {
    console.table(Object.fromEntries(Object.entries(tasks).map(([t, v]) => [t, Object.fromEntries([...COUNTS, 'wait_seconds'].map(k => [k, `${before[t]?.[k] ?? '?'} > ${v[k]}`]))])));
    const problems = worse(before, tasks); problems.forEach(p => console.log('more work than before: ' + p)); if (problems.length) process.exitCode = 1;
  }
}
module.exports = {worse, middle};
if (require.main === module) main(process.argv.slice(2)).catch(err => { console.error(err); process.exitCode = 1; });
