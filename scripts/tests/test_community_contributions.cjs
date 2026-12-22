const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

test('report form submits a reference anonymously and shows only aggregate credit', async () => {
  const html = fs.readFileSync('frontend/report.html', 'utf8');
  assert.match(html, /href="\/correction"/);
  const fields = {};
  for (const [, id] of html.matchAll(/id="([^"]+)"/g)) {
    fields[id] = {value: '', innerHTML: '', addEventListener(event, fn) { this[event] = fn; }, reset() {}};
  }
  let sent;
  const fetch = async (url, options) => {
    assert.equal(options.credentials, 'omit');
    if (options.method === 'POST') sent = {url, body: JSON.parse(options.body)};
    return {ok: true, json: async () => url.endsWith('/stats')
      ? {accepted_scam_reports: 2, accepted_attribution_references: 3, contact: 'private'}
      : {reference: 'fixture'}};
  };
  vm.runInNewContext(fs.readFileSync('frontend/report.js', 'utf8'), {
    document: {getElementById: id => fields[id]}, fetch
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.match(fields.rType.innerHTML, />attribution reference</);
  assert.match(fields.communityStats.textContent, /2 scam reports and 3 attribution references/);
  assert.doesNotMatch(fields.communityStats.textContent, /private/);
  fields.rType.value = 'attribution reference';
  fields.rEvidence.value = 'https://example.test/source';
  await fields.reportForm.submit({preventDefault() {}, submitter: {}});
  assert.equal(sent.url, '/api/v1/public/scam-reports');
  assert.equal(sent.body.scam_type, fields.rType.value);
  assert.equal(sent.body.evidence_urls, fields.rEvidence.value);
});
