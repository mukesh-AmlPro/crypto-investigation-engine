const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const read = name => fs.readFileSync(path.join(root, name), 'utf8');

test('browser downloads record an authenticated audit event before creating a download URL', () => {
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
});

test('known local export paths share the audited helper and avoid direct anchor downloads', () => {
  const paths = [
    'frontend/intel.js',
    'frontend/flow.js',
    'frontend/flow3d.js',
    'frontend/scamnetwork.js',
    'frontend/screening.js',
  ];
  for (const file of paths) {
    const source = read(file);
    assert.doesNotMatch(source, /URL\.createObjectURL\(/, file + ' must not create an unlogged local download URL');
    assert.doesNotMatch(source, /\.download\s*=\s*['\`]/, file + ' must not write a download anchor directly');
  }
  assert.match(read('frontend/intel.js'), /downloadBlob\(b, 'amlpro-graph\.png', 'investigation_graph'\)/);
  assert.match(read('frontend/flow.js'), /downloadBlob\(b, `amlpro-canvas-\$\{FC\.net\}\.png`, 'fund_flow_canvas_image'\)/);
});

test('download helper defaults to an API-accepted generic export kind', () => {
  assert.match(read('frontend/app.js'), /exportKind='general_investigation_export'/);
  assert.match(read('backend/app/client_export_audit.py'), /"general_investigation_export"/);
});
