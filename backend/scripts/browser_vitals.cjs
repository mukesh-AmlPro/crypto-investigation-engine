'use strict';
// S12.20: speed as a person feels it, on a processor slowed down four times, against the local server with invented chain data.
//   FCP  first content on the screen          LCP  largest content on the screen
//   CLS  how much the page jumps by itself    INP  longest answer to a click or key (delay, work and next picture)
//   result  from the click on the button until the result stands
// It fails when the middle of the runs is over a budget. The budgets and how they were chosen: docs/PERFORMANCE_BUDGETS.md.
// Before each round a fixed piece of work is timed. When this computer is slower than the one the budgets come from (another job runs, a small
// CI machine), the times get that much more room, at most four times; the jumps (CLS) never do.
// These are laboratory values: no slow network, no provider, no real phone, and no measurement of visitors.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const base = process.env.AMLPRO_LOOKUP_URL || 'http://localhost:8766', RUNS = Number(process.env.AMLPRO_VITALS_RUNS || 3), SLOW = 4, WORK_MS = 260;
const WALLET = '1FixtureWa11etxxxxxxxxxxxxxxxxxxxx';
// milliseconds, CLS without a unit
const BUDGETS = {
  home: {FCP: 1800, LCP: 2500, CLS: 0.1}, login: {FCP: 1800, LCP: 2500, CLS: 0.1, INP: 200}, overview: {FCP: 1800, LCP: 2500, CLS: 0.1},
  cases: {FCP: 1800, LCP: 2500, CLS: 0.1, INP: 200}, wallet: {CLS: 0.1, INP: 200, result: 2500}, trace: {CLS: 0.1, INP: 200, result: 2500}
};

const observe = () => {
  const v = window.__vitals = {FCP: null, LCP: null, CLS: 0, INP: 0, shifts: []};
  let first = 0, last = 0, sum = 0;
  const on = (type, seen, extra) => new PerformanceObserver(l => l.getEntries().forEach(seen)).observe({type, buffered: true, ...extra});
  on('paint', e => { if (e.name === 'first-contentful-paint') v.FCP = e.startTime; });
  on('largest-contentful-paint', e => { v.LCP = e.startTime; v.largest = (e.element?.id ? '#' + e.element.id : e.element?.tagName || '') + ' ' + String(e.element?.textContent || e.url || '').trim().slice(0, 30); });
  on('layout-shift', e => {   // the largest group of shifts, each within a second of the one before and five seconds in all (the definition of CLS)
    if (e.hadRecentInput) return;
    if (e.startTime - last > 1000 || e.startTime - first > 5000) { first = e.startTime; sum = 0; }
    last = e.startTime; sum += e.value; v.CLS = Math.max(v.CLS, sum);
    v.shifts.push([Math.round(e.startTime), +e.value.toFixed(4), (e.sources || []).slice(0, 4).map(s => (s.node?.id ? '#' + s.node.id : (s.node?.className && String(s.node.className).slice(0, 30)) || s.node?.nodeName) + ` ${Math.round(s.previousRect.y)}>${Math.round(s.currentRect.y)}`).join(', ')]);
  });
  on('event', e => { if (e.interactionId) v.INP = Math.max(v.INP, e.duration); }, {durationThreshold: 16});
};
const middle = list => { const s = list.filter(x => x !== null).sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };
const room = ms => Math.min(4, Math.max(1, ms / WORK_MS));
const over = (name, values, more = 1, budget = BUDGETS[name]) => Object.entries(budget).map(([k, max]) => [k, k === 'CLS' ? max : Math.round(max * more)]).filter(([k, max]) => values[k] === null || values[k] === undefined || values[k] > max).map(([k, max]) => `${name}: ${k} is ${values[k] ?? 'not measured'}, the budget is ${max}`);

// The time of one fixed piece of work under the same slowdown.
async function work(browser) {
  const page = await browser.newPage(); await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', {rate: SLOW});
  const ms = await page.evaluate(() => { const times = []; for (let r = 0; r < 5; r++) { const t = performance.now(), list = []; for (let i = 0; i < 60000; i++) list.push('x' + (i * 7919 % 60000)); list.sort(); document.body.innerHTML = list.slice(0, 2000).map(x => '<p>' + x + '</p>').join(''); document.body.offsetHeight; times.push(performance.now() - t); } return times.sort((a, b) => a - b)[2]; });
  await page.close(); return ms;
}

async function measure(browser, viewport) {
  const signedIn = await (async () => {
    const context = await browser.newContext({viewport}), page = await context.newPage();
    await page.goto(base + '/dashboard/');
    await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL); await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
    await page.locator('#loginButton').click(); await page.locator('#appShell:not(.hidden)').waitFor();
    const state = await context.storageState(); await context.close(); return state;
  })();
  const run = async (path, signed, work) => {
    const context = await browser.newContext({viewport, storageState: signed ? signedIn : undefined}), page = await context.newPage();
    page.setDefaultTimeout(30000); await page.addInitScript(observe);
    await (await context.newCDPSession(page)).send('Emulation.setCPUThrottlingRate', {rate: SLOW});
    await page.goto(base + path, {waitUntil: 'load'});
    const extra = await work(page) || {};
    await page.waitForTimeout(700);
    const v = await page.evaluate(() => window.__vitals); await context.close();
    return {...v, ...extra};
  };
  const quiet = page => page.waitForLoadState('networkidle'), clickTo = async (page, button, ready) => {
    await quiet(page); await page.evaluate(() => { window.__vitals.CLS = 0; window.__vitals.INP = 0; window.__vitals.shifts = []; });   // from here only the result counts
    await page.evaluate(sel => document.querySelector(sel).addEventListener('click', () => { window.__pressed = performance.now(); }, {capture: true}), button);
    await page.locator(button).click();
    await page.waitForFunction(ready); const result = await page.evaluate(() => performance.now() - window.__pressed);
    await quiet(page); return {result};
  };
  const steps = {
    home: () => run('/', false, quiet),
    login: () => run('/dashboard/', false, async page => { await page.locator('#loginEmail').click(); await page.keyboard.type('a@b.test'); await page.locator('#loginPassword').click(); await page.keyboard.type('abc'); }),
    overview: () => run('/dashboard/#overview', true, async page => { await page.locator('#dash-overview .ds-kpi').first().waitFor(); await quiet(page); }),
    cases: () => run('/dashboard/#cases', true, async page => { await page.locator('#dash-cases .ds-kpi').first().waitFor(); await quiet(page); await page.locator('#caseTitle').click(); await page.keyboard.type('abc'); }),
    wallet: () => run('/dashboard/#wallet', true, async page => { await page.locator('#walletNetwork option[value="bitcoin"]').waitFor({state: 'attached'}); await page.locator('#walletAddress').fill(WALLET); await page.locator('#walletNetwork').selectOption('bitcoin');
      return clickTo(page, '#walletGo', () => !document.getElementById('walletResult').classList.contains('hidden') && document.getElementById('wRisk').textContent.trim().length > 20); }),
    trace: () => run('/dashboard/#graph', true, async page => { await page.locator('#trNetwork option[value="bitcoin"]').waitFor({state: 'attached'}); await page.locator('#trSeed').fill(WALLET); await page.locator('#trNetwork').selectOption('bitcoin');
      return clickTo(page, '#traceForm button[type="submit"]', () => document.querySelectorAll('#graphWrap .gnode').length > 1); })
  };
  const out = {};
  for (const [name, step] of Object.entries(steps)) {
    const runs = []; for (let i = 0; i < RUNS; i++) runs.push(await step());
    out[name] = Object.fromEntries(['FCP', 'LCP', 'CLS', 'INP', 'result'].map(k => [k, middle(runs.map(r => r[k] ?? null))]).filter(([, x]) => x !== null).map(([k, x]) => [k, k === 'CLS' ? +x.toFixed(3) : Math.round(x)]));
    if (process.env.AMLPRO_VITALS_DETAIL) { const r = runs[runs.length - 1]; console.log('   ', name, 'largest:', r.largest, '| shifts:', JSON.stringify(r.shifts.sort((a, b) => b[1] - a[1]).slice(0, 5))); }
  }
  return out;
}

async function main() {
  const browser = await chromium.launch(process.env.AMLPRO_CHROME_CHANNEL ? {channel: process.env.AMLPRO_CHROME_CHANNEL} : {}), problems = [], started = Date.now();
  try {
    for (const viewport of [{width: 1440, height: 900}, {width: 360, height: 780}]) {
      const before = await work(browser), values = await measure(browser, viewport), ms = middle([before, before, await work(browser)].sort((a, b) => a - b).slice(-2)), more = room(ms);
      console.log(`${viewport.width} px, processor ${SLOW} times slower, middle of ${RUNS} runs; fixed work ${Math.round(ms)} ms, so ${more.toFixed(2)} times the room for times`); console.table(values);
      for (const name of Object.keys(BUDGETS)) problems.push(...over(name, values[name], more).map(p => `${viewport.width} px, ${p}`));
    }
  } finally { await browser.close(); }
  problems.forEach(p => console.log('over budget: ' + p));
  console.log(`Speed check took ${Math.round((Date.now() - started) / 1000)} s, ${problems.length} over budget`);
  assert.equal(problems.length, 0, 'speed budgets are exceeded, see above');
}
module.exports = {BUDGETS, middle, over, room, WORK_MS};
if (require.main === module) main().catch(err => { console.error(err); process.exitCode = 1; });
