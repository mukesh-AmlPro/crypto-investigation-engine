'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

async function checkCaseSelection() {
  const browser = await chromium.launch({channel:process.env.AMLPRO_CHROME_CHANNEL || undefined});
  try {
    const page = await browser.newPage();
    await page.setContent('<main id="caseDetail"><div class="card"><div id="cdCurrent"></div></div></main>');
    await page.evaluate(() => {
      window.selectedCaseId = null;
      window.signedInUser = {role:'super_admin', id:'fixture-user'};
      window.openCase = async id => { window.selectedCaseId = id; };
      window.posts = [];
      window.api = async (url, options) => {
        if (options?.method === 'POST') {
          window.posts.push(url);
          return new Promise(resolve => { window.finish = resolve; });
        }
        if (url.endsWith('/links')) return {decisions:['Monitor']};
        if (url.endsWith('/reviewer/decisions')) return {items:[{
          id:'d1', decision:'Monitor', actor_user_id:'another-user', origin:'analyst', review_status:'pending'
        }], current_decision_id:'d1'};
        if (url.endsWith('/reviewer')) return {id:'reviewer', status:'open', can_edit:false, reviewer_user_id:'fixture-user'};
        if (url.endsWith('/decisions')) return {items:[], current_decision_id:null};
        return {id:window.selectedCaseId, status:'open', can_edit:window.selectedCaseId !== 'readonly'};
      };
    });
    await page.addScriptTag({path:path.resolve(__dirname, '../../frontend/case-decision-log.js')});
    const form = page.locator('[data-role="decision-form"] form');
    await page.evaluate(() => window.openCase('readonly'));
    assert.equal(await form.count(), 0);
    await page.evaluate(() => window.openCase('first'));
    await form.locator('select').selectOption('Monitor');
    await form.locator('textarea').fill('Synthetic decision rationale.');
    await form.evaluate(node => { node.requestSubmit(); node.requestSubmit(); });
    assert.deepEqual(await page.evaluate(() => window.posts), ['/api/v1/cases/first/decisions']);
    await page.evaluate(() => window.openCase('second'));
    await form.locator('textarea').fill('Unsaved second case rationale.');
    await page.evaluate(() => window.finish({}));
    assert.equal(await form.locator('textarea').inputValue(), 'Unsaved second case rationale.');
    await form.locator('select').selectOption('Monitor');
    await page.evaluate(() => { window.selectedCaseId = 'third'; });
    await form.evaluate(node => node.requestSubmit());
    assert.equal(await page.evaluate(() => window.posts.length), 1);
    await page.evaluate(() => window.openCase('reviewer'));
    const review = page.locator('[data-role="review-form"] form');
    await page.locator('[data-role="review-form"] summary').click();
    await review.locator('textarea').fill('Synthetic reviewer rationale.');
    await review.evaluate(node => { node.requestSubmit(); node.requestSubmit(); });
    assert.deepEqual(await page.evaluate(() => window.posts), [
      '/api/v1/cases/first/decisions', '/api/v1/cases/reviewer/decisions/d1/review'
    ]);
    await page.evaluate(() => window.openCase('fourth'));
    await form.locator('textarea').fill('Fourth case rationale.');
    await page.evaluate(() => window.finish({}));
    assert.equal(await form.locator('textarea').inputValue(), 'Fourth case rationale.');
    console.log('Read-only cases, pending saves and stale decision forms verified.');
  } finally { await browser.close(); }
}
checkCaseSelection().catch(error => { console.error(error); process.exitCode = 1; });
