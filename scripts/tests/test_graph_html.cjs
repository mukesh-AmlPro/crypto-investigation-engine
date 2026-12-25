// S3.19.04: the script inside the offline graph file must be valid, and the investigation page must offer the file.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname, '../..');
const source = fs.readFileSync(path.join(root, 'backend/app/graph_html.py'), 'utf8');
const script = source.match(/SCRIPT = r"""\n([\s\S]*?)"""/)[1];
new Function(script);
assert.doesNotMatch(script, /innerHTML|insertAdjacent|document\.write|fetch\(|XMLHttp|import\(|localStorage/);
assert.match(fs.readFileSync(path.join(root, 'frontend/intel.js'), 'utf8'), /export\?format=html" download>Download offline graph/);
console.log('offline graph checks passed');
