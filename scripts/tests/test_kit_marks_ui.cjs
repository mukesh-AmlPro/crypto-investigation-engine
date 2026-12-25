// S10.11.03, S10.15.06: shared parts of recorded websites and known faults in their libraries. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const context = createContext({escapeHtml, fmtTime: v => v, document: {addEventListener() {}}, table: (h, r) => `<table>${h.join()}${r.flat().join()}</table>`});
runInContext(read('kitmarks.js'), context);
const {kitMarksHtml, librariesHtml} = context.kitMarksUi, evil = '<img src=x onerror=alert(1)>';
const safe = html => { assert.doesNotMatch(html, /<img|undefined|NaN|\[object/); assert.doesNotMatch(html, /same operator|same owner|scammer/i); return html; };
const site = {site: evil, case_id: 'c', case: evil, filename: evil, recorded_at: null, scripts: 3, left_out: 1, without_content: 0, marks: 2};
const base = {sites: [site], sites_compared: 2, not_read: [{filename: evil, reason: evil}], marks: [], mark_count: 0, pairs: [], kinds: {script: evil}, services_left_out: [{value: evil, why: evil}], platforms_left_out: 1, notes: [evil]};

let html = safe(kitMarksHtml(base));
assert.match(html, /No shared part was found in what was read/);
assert.match(html, /Not read, so unknown/);
html = safe(kitMarksHtml({...base, marks: [{kind: 'script', value: evil, names: [evil], sites: [site], recorded_in_cases: []}, {kind: 'address', value: evil, names: [], sites: [site], recorded_in_cases: [{title: evil}]}], mark_count: 9, pairs: [{sites: [evil, evil], marks: 2}]}));
assert.match(html, /7 more are not shown/);
assert.match(html, /Also a recorded wallet in/);
assert.match(safe(kitMarksHtml({...base, sites: []})), /no browser recording that could be read[\s\S]*signed out/);

const lib = {library: evil, version: '1.0', sites: [evil], state: 'checked', faults: [{id: evil, cve: [evil], summary: evil, severity: evil, fixed_in: []}], faults_total: 30, more: false};
const libs = {sites_read: 1, not_read: [], libraries: [lib, {...lib, version: null, state: 'no version stated', faults: null}, {...lib, state: 'not reachable', faults: null}, {...lib, faults: [], faults_total: 0}], looked_up: true, source: evil, retrieved_at: 'now', notes: [evil]};
html = safe(librariesHtml(libs));
for (const word of [/Not all are listed/, /no version stated/, /not reachable/, /No fault listed for this version/, /No repaired version stated/]) assert.match(html, word);
html = safe(librariesHtml({...libs, looked_up: false}));
assert.match(html, /Look up known faults/);
assert.doesNotMatch(html, /Known faults,/, 'nothing is claimed before the lookup');
assert.match(safe(librariesHtml({...libs, libraries: []})), /No known public library was recognised/);
assert.match(read('index.html'), /casecampaign\.js.*kitmarks\.js/);
console.log('kit mark UI checks passed');
