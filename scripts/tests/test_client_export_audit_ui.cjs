const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const read = name => fs.readFileSync(path.join(root, name), 'utf8');

test('browser-generated downloads are audited before a local file download starts', () => {
  const app = read('frontend/app.js');
  const start = app.indexOf('async function downloadBlob(');
  const end = app.indexOf('\nfunction download(', start);
  assert.notEqual(start, -1);
  assert.notEqual(end, -1);
  const helper = app.slice(start, end);
  const auditRequest = helper.indexOf("api('/api/v1/audit/client-exports'");
  const createUrl = helper.indexOf('URL.createObjectURL(blob)');
  const click = helper.indexOf('a.click()');
  assert.ok(auditRequest >= 0, 'central helper must submit the audit event');
  assert.ok(auditRequest < createUrl && createUrl < click, 'audit must succeed before a browser download starts');
  assert.match(helper, /contentSha256/);
  assert.match(helper, /byte_count:blob\.size/);
  assert.match(helper, /client_event_id:crypto\.randomUUID\(\)/);
  assert.match(helper, /Export was not downloaded because its audit record could not be saved/);
});

test('graph and canvas image exports do not bypass the audited download helper', () => {
  assert.match(read('frontend/intel.js'), /downloadBlob\(b, 'amlpro-graph\.png', 'investigation_graph'\)/);
  assert.match(read('frontend/flow.js'), /downloadBlob\(b, `amlpro-canvas-\$\{FC\.net\}\.png`, 'fund_flow_canvas_image'\)/);
  for (const file of ['frontend/flow.js', 'frontend/flow3d.js', 'frontend/scamnetwork.js', 'frontend/screening.js']) {
    const source = read(file);
    assert.doesNotMatch(source, /URL\.createObjectURL\(/, file + ' must use the shared audited helper for local files');
    assert.doesNotMatch(source, /\.download\s*=/, file + ' must not create a direct download anchor');
  }
  assert.match(read('frontend/intel.js'), /'application\/json', 'wallet_snapshot'/);
  assert.match(read('frontend/intel.js'), /'application\/json', 'investigation_graph'/);
  assert.match(read('frontend/flow.js'), /'application\/json', 'fund_flow_canvas'/);
  assert.match(read('frontend/flow3d.js'), /'text\/csv', 'fund_flow_transfers'/);
  assert.match(read('frontend/scamnetwork.js'), /'application\/json', 'scam_analysis'/);
});

test('download helper defaults to an API-accepted generic export kind', () => {
  assert.match(read('frontend/app.js'), /exportKind='general_investigation_export'/);
  assert.match(read('backend/app/client_export_audit.py'), /"general_investigation_export"/);
});
