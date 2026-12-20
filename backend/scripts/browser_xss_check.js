// Stored-XSS check: user-controlled text is saved through the real API, then every page that renders it
// is opened; the DOM must contain no element or attribute created from the payloads.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const BASE = process.env.BASE || 'http://localhost:8765';
const EMAIL = process.env.AMLPRO_BROWSER_TEST_EMAIL, PASSWORD = process.env.AMLPRO_BROWSER_TEST_PASSWORD;
const P = n => `"><img data-xss="${n}" src=x onerror="window.__xss='${n}'"><svg data-xss="${n}" onload="window.__xss='${n}'"></svg>'`;
const ETH = '0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed';
(async () => {
  const b = await chromium.launch(); const p = await b.newPage({viewport: {width: 1366, height: 900}});
  await p.goto(BASE + '/dashboard/');
  await p.fill('#loginEmail', EMAIL); await p.fill('#loginPassword', PASSWORD); await p.click('#loginButton');
  await p.waitForSelector('#appShell:not(.hidden)');
  const csrf = (await p.context().cookies()).find(c => c.name === 'amlpro_csrf')?.value || '';
  const post = async (path, data, method = 'POST') => {
    const r = await p.request.fetch(BASE + path, {method, data, headers: {'X-CSRF-Token': csrf}});
    return [r.status(), await r.json().catch(() => ({}))];
  };
  const seeded = {};
  seeded.case = await post('/api/v1/cases', {title: P('case-title'), description: P('case-desc'), subject_address: P('case-subj'), network: 'ethereum'});
  const caseId = seeded.case[1].id;
  seeded.note = await post(`/api/v1/cases/${caseId}/notes`, {body: P('case-note'), author: P('case-author')});
  seeded.inv = await post('/api/v1/workspace/investigations', {title: P('inv-title'), network: 'ethereum', address: ETH, notes: P('inv-notes')});
  seeded.watch = await post('/api/v1/workspace/watchlist', {network: 'ethereum', address: ETH, note: P('watch-note')});
  seeded.label = await post('/api/v1/labels', {network: 'ethereum', address: ETH, label: P('label'), source: P('label-src'),
                                              source_url: 'https://example.org/evidence', evidence_reference: P('label-ev'), entity: P('label-entity')});
  const scriptUrl = await post('/api/v1/labels', {network: 'ethereum', address: ETH, label: 'script url', source: 'x',
                                                  source_url: 'javascript:window.__xss="label-url"'});
  console.log('seeded', JSON.stringify(Object.fromEntries(Object.entries(seeded).map(([k, v]) => [k, v[0]]))));
  const findings = [];
  if (scriptUrl[0] !== 422) findings.push({where: 'api', problem: `javascript: label source URL answered ${scriptUrl[0]}, expected 422`});
  for (const [name, [status]] of Object.entries(seeded)) if (status !== 201) findings.push({where: 'seed', problem: `${name} answered ${status}`});
  const inspect = async where => {
    const r = await p.evaluate(() => ({
      injected: [...document.querySelectorAll('[data-xss]')].map(e => e.tagName + ':' + e.getAttribute('data-xss')),
      jsLinks: [...document.querySelectorAll('a[href]')].filter(a => /^\s*javascript:/i.test(a.getAttribute('href'))).map(a => a.getAttribute('href')),
      handlers: [...document.querySelectorAll('*')].filter(e => [...e.attributes].some(a => /^on/i.test(a.name))).length,
      flag: window.__xss || null}));
    if (r.injected.length || r.jsLinks.length || r.flag || r.handlers) findings.push({where, ...r});
    return r;
  };
  for (const page of ['overview', 'cases', 'investigations', 'watchlist', 'labels', 'accountSecurity']) {
    await p.goto(`${BASE}/dashboard/#${page}`); await p.waitForTimeout(1200); await inspect(page);
  }
  await p.goto(`${BASE}/dashboard/#cases`); await p.waitForTimeout(800);
  const caseBtn = p.locator(`[data-case-id="${caseId}"]`).first();
  if (await caseBtn.count()) { await caseBtn.click(); await p.waitForTimeout(1000); await inspect('case-detail'); }
  // The case API's authorization is covered in backend tests. This fixture exercises its workspace controls.
  let editable = false, reviewer = 'reviewer@example.test';
  await p.route(`**/api/v1/cases/${caseId}`, async route => {
    if (route.request().method() === 'PATCH') {
      reviewer = route.request().postDataJSON().reviewer_email;
      return route.fulfill({json: {id: caseId, reviewer_email: reviewer}});
    }
    const response = await route.fetch();
    return route.fulfill({response, json: {...await response.json(), can_edit: editable, reviewer_email: reviewer}});
  });
  await p.evaluate(id => openCase(id), caseId);
  await p.waitForFunction(() => document.querySelector('#selectedCaseMeta')?.textContent.includes('Read-only review')
    && document.querySelector('#cdForm button[type=submit]')?.disabled);
  if (await p.locator('#caseReviewerForm').isVisible() || !(await p.locator('#addCaseNote').isDisabled())
      || !(await p.locator('#verifyAllEvidence').isDisabled()) || !(await p.locator('#crJson').isEnabled())) {
    findings.push({where: 'case-reviewer', problem: 'Incorrect read-only workspace controls'});
  }
  editable = true;
  await p.evaluate(() => { signedInUser = {...signedInUser, role: 'super_admin'}; });
  await p.evaluate(id => openCase(id), caseId);
  const reviewerField = p.getByRole('textbox', {name: 'Case reviewer'});
  await reviewerField.fill('replacement@example.test');
  await p.getByRole('button', {name: 'Save reviewer'}).click();
  await p.getByText('Reviewer saved.', {exact: true}).waitFor();
  if (reviewer !== 'replacement@example.test') findings.push({where: 'case-reviewer', problem: 'Reviewer was not saved'});
  await p.getByRole('button', {name: 'Remove reviewer'}).click();
  await p.getByText('Reviewer removed.', {exact: true}).waitFor();
  if (reviewer !== '') findings.push({where: 'case-reviewer', problem: 'Reviewer was not removed'});

  await p.goto(`${BASE}/dashboard/#flow`);
  await p.waitForSelector('.page.active[data-page="flow"]');
  await p.evaluate(({address, alias}) => {
    const network = 'ethereum';
    const destination = '0x' + '22'.repeat(20);
    const transfer = {tx_hash: '0x' + 'ab'.repeat(32), from_address: address, to_address: destination, amount: '2', asset: 'ETH', source: 'Browser fixture provider',
      retrieved_at: '2026-12-09T00:00:00Z'};
    openCanvasFromTrace(network, address, [{...transfer, from: address, to: destination}]);
    const saved = JSON.parse(JSON.stringify(fcExportObject()));
    fcLoadObject(saved);
    const seed = FC.nodes.get(FC.seed);
    seed.alias = alias;
    FC.cache.set(seed.id, {network, transfers: [transfer]});
    fcRender();
  }, {address: ETH, alias: P('graph-alias')});
  const evidence = await p.evaluate(() => fcExportObject().transfers[0]);
  assert.equal(evidence.source, 'Browser fixture provider');
  assert.equal(evidence.retrieved_at, '2026-12-09T00:00:00Z');
  assert.equal(evidence.net, 'ethereum');
  assert.equal(evidence.from_address, ETH.toLowerCase());
  assert.equal(evidence.to_address, '0x' + '22'.repeat(20));
  const graph = p.getByRole('group', {name: 'Fund flow canvas'});
  const transfer = graph.getByRole('button', {name: /Transfers from/});
  const address = graph.getByRole('button', {name: new RegExp(ETH + '$')});
  const panel = p.getByRole('complementary', {name: 'Fund flow evidence'});
  await transfer.focus();
  await p.keyboard.press('Enter');
  assert.equal(await panel.evaluate(el => document.activeElement === el), true);
  assert.match(await panel.innerText(), /1 transfer\(s\) on canvas/);
  await panel.getByText('Browser fixture provider', {exact: true}).waitFor();
  const transferLink = panel.locator('[data-tx]');
  assert.equal(await transferLink.getAttribute('data-net'), 'ethereum');
  assert.equal(await transferLink.getAttribute('data-tx'), '0x' + 'ab'.repeat(32));
  assert.match(await panel.getByRole('heading', {level: 2}).innerText(), /→/);
  await panel.getByRole('heading', {level: 3, name: 'Source evidence'}).waitFor();
  await p.keyboard.press('Escape');
  assert.equal(await transfer.evaluate(el => document.activeElement === el), true);
  await p.keyboard.press('Tab');
  assert.equal(await address.evaluate(el => document.activeElement === el), true);
  await p.keyboard.press('Space');
  await panel.getByText('1 transfers retrieved', {exact: false}).waitFor();
  assert.equal(await panel.evaluate(el => document.activeElement === el), true);
  await inspect('flow-evidence');
  await p.keyboard.press('Escape');
  assert.equal(await address.evaluate(el => document.activeElement === el), true);
  const rendered = await p.evaluate(() => document.body.innerText.includes('data-xss='));
  console.log(JSON.stringify({payloadTextVisibleAsText: rendered, findings}));
  await b.close();
  process.exit(findings.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
