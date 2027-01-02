'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/screening.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));

function dashboard() {
  const elements = new Map();
  const downloads = [];
  const replies = [];
  function element(id) {
    if (!elements.has(id)) {
      const classes = new Set(['hidden']);
      elements.set(id, {
        value: id === 'scTxHash' ? 'tx-hash' : id === 'scAddrs' ? 'wallet' : 'bitcoin',
        listeners: {},
        classList: {
          add: value => classes.add(value),
          remove: value => classes.delete(value),
          contains: value => classes.has(value),
        },
        addEventListener(name, handler) { this.listeners[name] = handler; },
      });
    }
    return elements.get(id);
  }
  runInNewContext(source, {
    URL,
    $: element,
    document: { addEventListener: (_event, handler) => handler() },
    window: { addEventListener() {} },
    setInterval() { return 0; },
    escapeHtml,
    csvEscape: value => '"' + String(value ?? '').replace(/"/g, '""') + '"',
    api: async () => {
      const reply = replies.shift();
      if (reply instanceof Error) throw reply;
      return reply;
    },
    download: (name, data) => downloads.push({ name, data }),
    fmtTime: value => value,
    addrLink: (_network, address) => escapeHtml(address),
    txLink: (_network, hash) => escapeHtml(hash),
    table: (_headers, rows) => rows.flat().join(' '),
  });
  return { element, downloads, replies };
}

const submit = { preventDefault() {} };

test('address screening shows sanctions match basis separately from analyst disposition', async () => {
  const { element, replies } = dashboard();
  const version = {id: 'test-snapshot', source: 'Synthetic test source', sha256: 'b'.repeat(64),
    retrieved_at: '2026-12-10T00:00:00Z', publish_date: '2026-12-09'};
  const makeResult = (address, classification, matches) => ({
    ...row, network: 'ethereum', address, status: 'Suspicious / Under Review', status_rank: 4,
    reasons: ['Synthetic fixture only'], sanctions: {classification, dataset_available: true,
      dataset_stale: false, dataset_version: version, ...matches},
    labels: [], direct_exposure: [], indirect_exposure: [], data_gaps: [],
    freshness: {screened_at: '2026-12-10T01:00:00Z'},
  });
  replies.push({
    network: 'ethereum', counts: {'Suspicious / Under Review': 4}, invalid: [],
    results: [
      makeResult('0xAbC0000000000000000000000000000000000001', 'Confirmed sanctions address match', {
        confirmed: [{source: 'Synthetic test source', source_url: 'https://example.test/list',
          address: '0xAbC0000000000000000000000000000000000001', entity_name: 'Synthetic test entity',
          listed_networks: ['ethereum'], programs: ['TEST-ONLY']}], potential: [], historical: [],
      }),
      makeResult('0xabc0000000000000000000000000000000000002', 'Confirmed sanctions address match', {
        confirmed: [{source: 'Synthetic test source', source_url: 'https://example.test/list',
          address: '0xAbC0000000000000000000000000000000000002', entity_name: 'Synthetic normalized record',
          listed_networks: ['ethereum'], programs: []}], potential: [], historical: [],
      }),
      makeResult('0xAbC0000000000000000000000000000000000003', 'Potential match', {
        confirmed: [], potential: [{source: 'Synthetic test source', source_url: 'https://example.test/list',
          address: '0xAbC0000000000000000000000000000000000003', entity_name: 'Synthetic possible record',
          listed_networks: ['polygon'], programs: [], reason: 'Synthetic fixture: same address key is listed on a different EVM chain.'}],
        historical: [],
      }),
      makeResult('0xAbC0000000000000000000000000000000000004', 'Historical exposure', {
        confirmed: [], potential: [], historical: [{
          address: '0xAbC0000000000000000000000000000000000004', entity_name: 'Synthetic historical record',
          listed_networks: ['ethereum'], programs: [], removed_version: 'test-removed-snapshot'}],
      }),
    ],
    note: 'Test-only synthetic fixture; no real address or attribution.', methodology_version: 'fixture-only',
  });
  await element('scForm').listeners.submit(submit);
  const html = element('scResult').innerHTML;
  assert.match(html, /Sanctions evidence \(separate from risk score\)/);
  assert.match(html, /Exact address match for this network/);
  assert.match(html, /Listed address:<\/b> 0xAbC0000000000000000000000000000000000001/);
  assert.match(html, /Case-normalized address-key match for this network/);
  assert.match(html, /Possible cross-network EVM address match/);
  assert.match(html, /Synthetic fixture: same address key is listed on a different EVM chain/);
  assert.match(html, /Historical address match; removed from the active snapshot/);
  assert.ok(html.includes('Source:</b> unavailable'));
  assert.match(html, /removed in snapshot test-removed-snapshot/);
  assert.match(html, /published 2026-12-09/);
  assert.match(html, /retrieved 2026-12-10T00:00:00Z/);
  assert.match(html, /href="https:\/\/example\.test\/list"/);
  assert.match(html, /Analyst disposition/);
  assert.match(html, /no human review decision is recorded here/);
  assert.match(html, /Potential match; analyst review is required/);
  assert.doesNotMatch(html, /criminal|offender/i);
});
const row = {
  network: 'bitcoin',
  address: 'wallet',
  status: 'Insufficient Data',
  status_rank: 6,
  reasons: [' =free-text'],
  sanctions: { classification: 'Insufficient data', confirmed: [], dataset_stale: true,
    dataset_version: {id: 'snapshot-1', source: 'Fixture SDN', sha256: 'a'.repeat(64), retrieved_at: '2026-11-28T00:00:00Z'} },
  labels: [{ label: 'Fixture, "quoted"', source: 'fixture label', classification: 'Review',
    source_url: 'javascript:void(0)' }],
  direct_exposure: [],
  indirect_exposure: [],
  data_gaps: ['Stale dataset'],
  freshness: { screened_at: '2026-12-08T00:00:00Z' },
};

test('missing sanctions snapshot is reported as unavailable rather than a clean result', async () => {
  const { element, replies } = dashboard();
  replies.push({
    network: 'bitcoin', counts: { 'Insufficient Data': 1 }, invalid: [],
    results: [{
      ...row, status: 'Insufficient Data', status_rank: 6,
      sanctions: {classification: 'Insufficient data', confirmed: [], potential: [], historical: [],
        dataset_available: false, dataset_stale: null, dataset_version: {}},
    }],
    note: 'Test-only missing-snapshot fixture.', methodology_version: 'fixture-only',
  });
  await element('scForm').listeners.submit(submit);
  const html = element('scResult').innerHTML;
  assert.ok(html.includes('OFAC snapshot:</b> unavailable'));
  assert.match(html, /could not be assessed because no verified snapshot is available/);
  assert.doesNotMatch(html, /No exact, potential or historical address match was returned in this list snapshot/);
});

test('transaction export has separate records, plain-text cells and data gaps', async () => {
  const { element, replies, downloads } = dashboard();
  replies.push({ network: 'bitcoin', tx_hash: 'tx-hash', counts: {}, results: [row],
    transaction: { source: 'provider', source_url: 'javascript:void(0)' }, invalid_addresses: [] });
  await element('scTxForm').listeners.submit(submit);
  assert.match(element('scTxResult').innerHTML, /Stale dataset/);
  assert.doesNotMatch(element('scTxResult').innerHTML, /href="javascript:/);
  element('scTxCsv').listeners.click();
  const [header, record] = downloads[0].data.split('\n');
  assert.match(header, /"data_gaps"/);
  assert.match(header, /"sanctions_snapshot_status","transaction_source","transaction_source_url","sanctions_last_successful_sync","sanctions_last_failed_sync","sanctions_freshness_warning","transfer_rule_outcome"$/);
  assert.match(record, /"","","Sync metadata unavailable","Assessment unavailable"$/);
  assert.ok(record.includes('"\' =free-text"'));
  assert.ok(record.includes('"Stale dataset"'));
  assert.ok(record.includes('""quoted""'));
  assert.ok(record.includes('"snapshot-1","Fixture SDN","' + 'a'.repeat(64) + '","2026-11-28T00:00:00Z","stale","provider"'));
});

test('failed address screening invalidates the previous export', async () => {
  const { element, replies, downloads } = dashboard();
  replies.push({ network: 'bitcoin', counts: {}, results: [row], invalid: [] }, new Error('Provider unavailable'));
  await element('scForm').listeners.submit(submit);
  assert.doesNotMatch(element('scResult').innerHTML, /href="javascript:/);
  element('scCsv').listeners.click();
  assert.equal(downloads.length, 1);
  assert.match(downloads[0].data, /"sanctions_snapshot_id"/);
  assert.match(downloads[0].data, /"snapshot-1".*"stale"/);
  await element('scForm').listeners.submit(submit);
  assert.equal(element('scCsv').classList.contains('hidden'), true);
  element('scCsv').listeners.click();
  assert.equal(downloads.length, 1);
});

test('empty sanctions evidence needs a current snapshot and complete match groups', async () => {
  const { element, replies } = dashboard();
  const snapshot = {classification:'No match found', confirmed:[], potential:[], historical:[],
    dataset_version:{id:'fixture'}, dataset_available:true, dataset_stale:false};
  async function screen(overrides) {
    replies.push({network:'bitcoin', counts:{}, invalid:[],
      results:[{...row, sanctions:{...snapshot, ...overrides}}], note:'Synthetic', methodology_version:'fixture'});
    await element('scForm').listeners.submit(submit);
    return element('scResult').innerHTML;
  }
  const empty = /No exact, potential or historical address match was returned/;
  assert.match(await screen({}), empty);
  for (const data of [{dataset_stale:true}, {dataset_stale:null}, {dataset_available:false},
    {dataset_version:{}}, {classification:'Potential match'}, {historical:null}, {confirmed:[null]}]) {
    assert.doesNotMatch(await screen(data), empty);
  }
  const mixed = await screen({classification:'Potential match', confirmed:'invalid',
    potential:[null, {address:'synthetic-address'}]});
  assert.match(mixed, /missing or malformed/);
  assert.match(mixed, /synthetic-address/);
});

test('address and transaction screening never style unknown results as a direct non-match', async () => {
  for (const transaction of [false, true]) {
    const { element, replies } = dashboard();
    const statuses = ['No Direct Match Found', 'Insufficient Data', 'Official Sanctions Match',
      'constructor', '<new classification>', null];
    replies.push({network:'bitcoin', invalid:[], invalid_addresses:[], tx_hash:'fixture',
      counts:{'constructor':1, 'No Direct Match Found':1}, transaction:{source:'fixture'},
      results:statuses.map(status => ({...row, status}))});
    await element(transaction ? 'scTxForm' : 'scForm').listeners.submit(submit);
    const html = element(transaction ? 'scTxResult' : 'scResult').innerHTML;
    assert.equal((html.match(/class="badge b-ok"/g) || []).length, 2);
    assert.match(html, /b-ok">No Direct Match Found</);
    assert.match(html, /b-bad">Official Sanctions Match</);
    assert.match(html, /b-warn">Insufficient Data</);
    assert.match(html, /b-warn">Unrecognized result: constructor: 1</);
    assert.match(html, /b-warn">Unrecognized result: &lt;new classification&gt;</);
    assert.match(html, /b-warn">Result unavailable</);
  }
});

const syncFixture = {
  source: 'Synthetic source (test fixture only)',
  version_id: 'fixture-v1',
  last_successful_sync: '2026-12-12T00:00:00Z',
  publication_date: '2026-12-10',
  age_hours: 28,
  last_failed_sync: '2026-12-12T01:00:00Z',
  warning: 'The latest sync attempt failed; results use the previous successful version.',
};

test('address screening displays sanctions sync provenance and warning separately', async () => {
  const { element, replies } = dashboard();
  replies.push({
    network: 'ethereum', counts: {'Suspicious / Under Review': 1}, invalid: [],
    results: [{
      ...row, network: 'ethereum', address: 'synthetic-wallet-fixture',
      sanctions: {...row.sanctions, sync_status: {...syncFixture}},
    }],
    note: 'Synthetic test fixture only; no real sanctions intelligence.',
    methodology_version: 'test-fixture-only',
  });
  await element('scForm').listeners.submit(submit);
  const html = element('scResult').innerHTML;
  assert.match(html, /OFAC SDN source and freshness/);
  assert.match(html, /Synthetic source \(test fixture only\)/);
  assert.match(html, /fixture-v1/);
  assert.match(html, /Publication date:<\/b> 2026-12-10/);
  assert.match(html, /Last successful sync:<\/b> 2026-12-12T00:00:00Z/);
  assert.match(html, /Age at screening:<\/b> 28 hours/);
  assert.match(html, /Latest failed sync:<\/b> 2026-12-12T01:00:00Z/);
  assert.match(html, /Freshness warning:<\/b> The latest sync attempt failed/);
  assert.doesNotMatch(html, /raw failure detail|password|secret/i);
});

test('transaction screening displays participant sync provenance and warning', async () => {
  const { element, replies } = dashboard();
  replies.push({
    network: 'ethereum', tx_hash: 'synthetic-transaction-fixture', counts: {},
    transaction: {status: 'success', source: 'fixture provider'}, addresses_screened: 1,
    invalid_addresses: [], note: 'Synthetic test fixture only; no real transaction evidence.',
    results: [{
      ...row, network: 'ethereum', address: 'synthetic-wallet-fixture',
      sanctions: {...row.sanctions, sync_status: {...syncFixture, age_hours: 0.9}},
    }],
  });
  await element('scTxForm').listeners.submit(submit);
  const html = element('scTxResult').innerHTML;
  assert.match(html, /OFAC SDN source and freshness/);
  assert.match(html, /Synthetic source \(test fixture only\)/);
  assert.match(html, /2026-12-10/);
  assert.match(html, /OFAC SDN list at screening: stale · Latest sync failed/);
  assert.ok(html.includes('Age at screening:</b> 0.9 hours'));
  assert.match(html, /Freshness warning:/);
});

test('screening states unavailable freshness when sync metadata is absent', async () => {
  const { element, replies } = dashboard();
  replies.push({
    network: 'bitcoin', counts: {'Insufficient Data': 1}, invalid: [],
    results: [{...row, sanctions: {...row.sanctions, sync_status: undefined}}],
    note: 'Legacy fixture without sync metadata.', methodology_version: 'test-fixture-only',
  });
  await element('scForm').listeners.submit(submit);
  const html = element('scResult').innerHTML;
  assert.match(html, /Sync metadata is unavailable in this API response/);
  assert.doesNotMatch(html, /No freshness warning was reported by the API/);
});

test('both CSV exports preserve per-address sync warnings and omit internal errors', async () => {
  for (const tx of [false, true]) {
    const { element, replies, downloads } = dashboard();
    const sync = {...syncFixture, warning: '=fixture', error: 'internal detail'};
    replies.push({network: 'bitcoin', counts: {}, invalid: [], invalid_addresses: [],
      transaction: {source: 'fixture'}, tx_hash: 'fixture', results: [
        {...row, sanctions: {...row.sanctions, sync_status: sync}},
        {...row, address: 'another', sanctions: {...row.sanctions, sync_status: {last_successful_sync: '2026-12-13T00:00:00Z'}}},
      ]});
    await element(tx ? 'scTxForm' : 'scForm').listeners.submit(submit);
    element(tx ? 'scTxCsv' : 'scCsv').listeners.click();
    const [header, failed, fresh] = downloads[0].data.split('\n');
    const headerSuffix = tx ? '' : ',"history_coverage","history_source","history_retrieved_at","history_transfer_count"';
    const empty = tx ? '' : ',"","","","",""';                                      // no score was saved with these rows
    const rowSuffix = tx ? '' : ',"Coverage unverified","","",""';
    assert.ok(header.endsWith('"sanctions_last_successful_sync","sanctions_last_failed_sync","sanctions_freshness_warning"' + headerSuffix + ',"transfer_rule_outcome"' + (tx ? '' : ',"risk_score","risk_band","known_as","counterparties_known_pct","exposure"')));
    assert.ok(failed.endsWith(`"2026-12-12T00:00:00Z","2026-12-12T01:00:00Z","'=fixture"` + rowSuffix + ',"Assessment unavailable"' + empty));
    assert.ok(fresh.endsWith('"2026-12-13T00:00:00Z","",""' + rowSuffix + ',"Assessment unavailable"' + empty));
    assert.doesNotMatch(downloads[0].data, /internal detail/);
  }
});

test('address summaries and CSV distinguish sync warnings from stale and unverifiable snapshots', async () => {
  const sync = {...syncFixture, warning: null, last_failed_sync: null};
  const base = {...row.sanctions, dataset_available: true, dataset_stale: false,
    dataset_version: {id: sync.version_id, retrieved_at: sync.last_successful_sync}, sync_status: sync};
  for (const [patch, expected] of [
    [{}, 'current'],
    [{sync_status: {...sync, warning: 'Older than 48 hours', age_hours: 49}}, 'freshness warning'],
    [{dataset_stale: true}, 'stale'],
    [{dataset_available: false}, 'unavailable'],
    [{sync_status: {}}, 'freshness unverified'],
    [{sync_status: {...sync, warning: undefined}}, 'freshness unverified'],
    [{sync_status: {...sync, age_hours: ''}}, 'freshness unverified'],
    [{sync_status: {...sync, age_hours: -1}}, 'freshness unverified'],
    [{sync_status: {...sync, version_id: 'another'}}, 'freshness unverified'],
    [{sync_status: {...sync, last_successful_sync: '2026-12-11T00:00:00Z'}}, 'freshness unverified'],
  ]) {
    const {element, replies, downloads} = dashboard();
    replies.push({network: 'bitcoin', counts: {}, invalid: [], results: [{...row, sanctions: {...base, ...patch}}]});
    await element('scForm').listeners.submit(submit);
    const html = element('scResult').innerHTML;
    assert.ok(html.split('</summary>')[0].includes('OFAC SDN list at screening: ' + expected + '</span>'));
    assert.doesNotMatch(html, /Age at screening:<\/b> 0 hours/);
    element('scCsv').listeners.click();
    assert.ok(downloads[0].data.includes('"' + sync.last_successful_sync + '","' + expected + '"'));
  }
});

test('address history shows bounded coverage, original page time and safe source text in UI and CSV', async () => {
  const {element, replies, downloads} = dashboard();
  const history = {status: 'PARTIAL', source: '=fixture<em>', retrieved_at: '2026-01-02T00:00:00Z', transfer_count: 0};
  replies.push({network: 'bitcoin', counts: {}, invalid: [], results: [
    {...row, history_evidence: history}, {...row, history_evidence: {status: 'NOT_REQUESTED'}},
    {...row, history_evidence: {status: 'UNAVAILABLE'}}, row,
  ]});
  await element('scForm').listeners.submit(submit);
  const html = element('scResult').innerHTML;
  assert.match(html, /Partial history · Source: =fixture&lt;em&gt; · Retrieved: 2026-01-02T00:00:00Z · Transfers on page: 0/);
  for (const label of ['Not requested', 'Unavailable', 'Coverage unverified']) {
    assert.ok(html.includes('Exposure history:</b> ' + label));
  }
  element('scCsv').listeners.click();
  const [header, partial, skipped, unavailable, legacy] = downloads[0].data.split('\n');
  assert.match(header, /"history_coverage","history_source","history_retrieved_at","history_transfer_count"/);
  assert.match(partial, /"Partial history","'=fixture<em>","2026-01-02T00:00:00Z","0"/);
  assert.match(skipped, /"Not requested","","",""/);
  assert.match(unavailable, /"Unavailable","","",""/);
  assert.match(legacy, /"Coverage unverified","","",""/);
});

test('transfer rule outcomes remain separate from the primary sanctions decision', async () => {
  const {element, replies, downloads} = dashboard();
  const exact = {...row, status: 'Official Sanctions Match', status_rank: 1, rule_status: 'MATCHED',
    sanctions: {...row.sanctions, classification: 'Confirmed sanctions address match'}};
  replies.push({network: 'bitcoin', counts: {}, invalid: [], results: [
    exact, {...row, rule_status: 'NO_HITS_ON_PAGE'}, {...row, rule_status: 'UNAVAILABLE'},
    {...row, rule_status: 'EMPTY_PAGE'}, {...row, rule_status: 'NO_ACTIVE_RULES'}, row,
  ]});
  await element('scForm').listeners.submit(submit);
  const html = element('scResult').innerHTML;
  assert.match(html.split('</details>')[0], /Official Sanctions Match.*Organisation transfer rules:<\/b> Rule matches found/s);
  for (const label of ['No rule hits on the retrieved page', 'History unavailable', 'No transfers on the retrieved page',
    'No active rules', 'Assessment unavailable']) {
    assert.ok(html.includes('Organisation transfer rules:</b> ' + label));
  }
  element('scCsv').listeners.click();
  assert.match(downloads[0].data.split('\n')[1], /"Official Sanctions Match".*"Confirmed sanctions address match".*"Rule matches found","","","","",""$/);
  replies.push({network: 'bitcoin', tx_hash: 'fixture', counts: {}, invalid_addresses: [],
    transaction: {source: 'fixture'}, results: [{...exact, rule_status: 'NOT_REQUESTED'}]});
  await element('scTxForm').listeners.submit(submit);
  element('scTxCsv').listeners.click();
  assert.match(downloads[1].data, /"Confirmed sanctions address match".*"Not requested"$/);
  assert.match(element('scTxResult').innerHTML, /Organisation transfer rules:<\/b> Not requested/);
});

test('UK evidence retains its own snapshot when OFAC coverage is missing', async () => {
  const {element, replies} = dashboard();
  replies.push({network: 'tron', counts: {}, invalid: [], results: [{...row, sanctions: {
    classification: 'Confirmed sanctions address match', dataset_available: false, confirmed: [
      {address: 'wallet', source: 'UK Sanctions List', last_version: 'uk-<fixture>'}],
    potential: [], historical: [],
  }}]});
  await element('scForm').listeners.submit(submit);
  const html = element('scResult').innerHTML;
  assert.match(html, /UK Sanctions List/);
  assert.match(html, /Last listed in snapshot:<\/b> uk-&lt;fixture&gt;/);
  assert.match(html, /OFAC screening could not be assessed/);
  assert.doesNotMatch(html, /A sanctions-list match could not be assessed/);
});

test('address screening shows source and use of funds by category, and says when transactions were not read', async () => {
  const { element, replies } = dashboard();
  const base = {
    ...row, network: 'bitcoin', status: 'High-Risk Exposure', status_rank: 3, reasons: ['Synthetic fixture only'],
    labels: [], direct_exposure: [], indirect_exposure: [], data_gaps: [], freshness: { screened_at: '2026-12-10T01:00:00Z' },
  };
  replies.push({
    network: 'bitcoin', counts: { 'High-Risk Exposure': 2 }, invalid: [], note: 'Synthetic fixture.', methodology_version: 'fixture-only',
    results: [
      { ...base, address: 'tb1-read', source_use: {
        methodology: 'exposure-breakdown-2 (2026-12-18)', period: ['2026-01-01T00:00:00Z', '2026-01-02T00:00:00Z'],
        note: 'Unknown means no label, not clean. Leads, not proof.',
        source_of_funds: { BTC: { total: 4, transfers: 2, unknown_share_pct: 25, by_category: {
          unknown: { value: 1, transfers: 1, share_pct: 25 }, scam: { value: 3, transfers: 1, share_pct: 75 } } } },
        use_of_funds: { BTC: { total: 2, transfers: 1, unknown_share_pct: 0, by_category: {
          '<img src=x>': { value: 2, transfers: 1, share_pct: 100 } } } },
      } },
      { ...base, address: 'tb1-unread', source_use: null },
    ],
  });
  await element('scForm').listeners.submit(submit);
  const html = element('scResult').innerHTML;
  assert.match(html, /Source and use of funds \(transactions read only\)/);
  assert.match(html, /Source \(incoming\) BTC 4 .*scam 75% \(1\) · unknown 25% \(1\) 25%/);
  assert.match(html, /Use \(outgoing\) BTC/);
  assert.ok(html.includes('&lt;img src=x&gt; 100%') && !html.includes('<img src=x>'));
  assert.match(html, /not clean\. Leads, not proof\. · exposure-breakdown-2/);
  assert.match(html, /not available, because this screening did not read the address's transactions/);
});
