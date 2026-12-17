'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('frontend/intelreview.js', 'utf8');
function extract(name) {
  const start = source.search(new RegExp('function\\s+' + name + '\\s*\\('));
  assert.notEqual(start, -1, name + ' should exist');
  let depth = 0, open = source.indexOf('{', start);
  for (let i = open; i < source.length; i++) {
    if (source[i] === '{') depth++;
    else if (source[i] === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error('Unclosed function ' + name);
}
function load(names) {
  const context = vm.createContext({ URL, encodeURIComponent, String, Array, Number, Object });
  vm.runInContext(names.map(extract).join('\n') + '\nthis.result = {divergenceEscape, divergenceSafeUrl, divergenceRequestPath, sourceDivergenceErrorMessage, renderSourceDivergence};', context);
  return context.result;
}

test('divergent categories preserve both source records and require analyst review without attribution', () => {
  const ui = load(['divergenceEscape','divergenceSafeUrl','divergenceRequestPath','sourceDivergenceErrorMessage','renderSourceDivergence']);
  const html = ui.renderSourceDivergence({
    network:'ethereum', address:'0xsynthetic', state:'CATEGORY_DIVERGENCE_REVIEW', category_divergence:true,
    source_count:2, unverified_source_metadata_count:1,
    interpretation:'Different source categories may describe coexisting roles.',
    source_reports:[
      {source_url:'https://source-a.example/report',sources:['Synthetic Source A'],categories:['exchange'],classifications:['PUBLICLY REPORTED'],confidence:['medium'],publication_dates:['2026-01-02'],last_reviewed:['2026-02-03']},
      {source_url:'https://source-b.example/report',sources:['Synthetic Source B'],categories:['scam'],classifications:['UNVERIFIED'],confidence:['low'],publication_dates:[],last_reviewed:[]}
    ]
  });
  assert.match(html,/requires analyst review/i);
  assert.match(html,/Synthetic Source A/);
  assert.match(html,/Synthetic Source B/);
  assert.match(html,/Source-reported category:.*exchange/);
  assert.match(html,/Source-reported category:.*scam/);
  assert.match(html,/do not prove a source is wrong/);
  assert.match(html,/does not change labels, screening results, or risk scores/);
  assert.match(html,/rel="noopener noreferrer"/);
  assert.doesNotMatch(html,/<button|data-decision|rescore/i);
});

test('matching categories do not claim source truth or independent verification', () => {
  const ui=load(['divergenceEscape','divergenceSafeUrl','divergenceRequestPath','sourceDivergenceErrorMessage','renderSourceDivergence']);
  const html=ui.renderSourceDivergence({state:'CORROBORATING_CATEGORIES',category_divergence:false,source_count:2,
    unverified_source_metadata_count:0,source_reports:[{source_url:'https://a.example',sources:['A'],categories:['exchange']},{source_url:'https://b.example',sources:['B'],categories:['exchange']}]});
  assert.match(html,/matching category sets/);
  assert.match(html,/does not independently verify source truth/);
});

test('unsafe source URL is not made clickable and text is HTML escaped', () => {
  const ui=load(['divergenceEscape','divergenceSafeUrl','divergenceRequestPath','sourceDivergenceErrorMessage','renderSourceDivergence']);
  const html=ui.renderSourceDivergence({state:'SINGLE_SOURCE',source_count:1,unverified_source_metadata_count:0,
    source_reports:[{source_url:'javascript:alert(1)',sources:['<img src=x onerror=alert(1)>'],categories:['<script>bad</script>']}]});
  assert.doesNotMatch(html,/href="javascript:/);
  assert.match(html,/&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html,/&lt;script&gt;bad&lt;\/script&gt;/);
  assert.match(html,/safe HTTP\(S\) source link was not returned/);
});

test('unknown or malformed API state and empty states remain explicit', () => {
  const ui=load(['divergenceEscape','divergenceSafeUrl','divergenceRequestPath','sourceDivergenceErrorMessage','renderSourceDivergence']);
  assert.match(ui.renderSourceDivergence({state:'NO_LABELS',source_count:0,unverified_source_metadata_count:0,source_reports:[]}),/No approved stored labels/);
  assert.match(ui.renderSourceDivergence({state:'SOURCE_METADATA_INSUFFICIENT',source_count:0,unverified_source_metadata_count:2,source_reports:[]}),/lack sufficient safe source metadata/);
  assert.match(ui.renderSourceDivergence({state:'OTHER',source_count:0,unverified_source_metadata_count:0,source_reports:'bad'}),/malformed/);
});

test('request path encodes network and address as single path components', () => {
  const ui=load(['divergenceEscape','divergenceSafeUrl','divergenceRequestPath','sourceDivergenceErrorMessage','renderSourceDivergence']);
  assert.equal(ui.divergenceRequestPath('ethereum','0xabc/def'),'/api/v1/labels/source-divergence/ethereum/0xabc%2Fdef');
});

test('safe source URLs allow only credential-free HTTP(S)', () => {
  const ui=load(['divergenceEscape','divergenceSafeUrl','divergenceRequestPath','sourceDivergenceErrorMessage','renderSourceDivergence']);
  assert.equal(ui.divergenceSafeUrl('https://user:pass@example.com/path'),'');
  assert.equal(ui.divergenceSafeUrl('ftp://example.com/path'),'');
  assert.equal(ui.divergenceSafeUrl('https://example.com/path'),'https://example.com/path');
});

test('authorization, invalid-address, unsupported-network, and retryable errors stay distinct and safe', () => {
  const ui=load(['divergenceEscape','divergenceSafeUrl','divergenceRequestPath','sourceDivergenceErrorMessage','renderSourceDivergence']);
  assert.match(ui.sourceDivergenceErrorMessage({status:401}),/not authorized/);
  assert.match(ui.sourceDivergenceErrorMessage({status:403}),/not authorized/);
  assert.match(ui.sourceDivergenceErrorMessage({status:422}),/address is invalid/);
  assert.match(ui.sourceDivergenceErrorMessage({status:404}),/network is unsupported or this server/);
  assert.equal(ui.sourceDivergenceErrorMessage({status:500,message:'sensitive server detail'}),'Stored source comparison could not be loaded. Try again later.');
  const mount=source.slice(source.indexOf('function mountSourceDivergence()'),source.indexOf('async function loadReports()'));
  assert.match(mount,/Loading stored label source comparison/);
  assert.match(mount,/role="status" aria-live="polite"/);
  assert.match(mount,/button.disabled = false/);
});

test('incomplete comparisons cannot claim corroboration', () => {
  const ui = load(['divergenceEscape','divergenceSafeUrl','divergenceRequestPath','sourceDivergenceErrorMessage','renderSourceDivergence']);
  const data = {state:'CORROBORATING_CATEGORIES', source_count:2, source_reports:[], unverified_source_metadata_count:0};
  assert.match(ui.renderSourceDivergence(data), /malformed/);
  assert.match(ui.renderSourceDivergence({...data, source_count:0, state:'constructor'}), /unrecognized/);
});
