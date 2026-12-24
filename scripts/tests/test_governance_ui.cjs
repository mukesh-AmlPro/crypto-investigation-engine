// S5.12.01, S5.12.05, S6.13.03: the DAO governance card and its alert option.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const context = {escapeHtml, document: {addEventListener() {}}, fmtTime: v => v, addrLink: (net, a, label) => `<button>${escapeHtml(label)}</button>`};
runInNewContext(read('governance.js'), context);
const {proposalsHtml, votesHtml} = context.governanceUi;
const A = '0x' + 'a'.repeat(40), T = '0x' + 'b'.repeat(40), evil = '<img src=x onerror=alert(1)>';

const proposal = {proposal_id: '7', proposer: A, block: 900, tx_hash: '0x1', start: '910', end: '950', starts_at: null, ends_at: null, voting_unit: 'block', voting_seconds: 480,
  state_now: 'Active', timestamp: null, description: evil, description_cut: true, indicators: [{id: 'owner', text: 'Calls a function that changes who owns', actions: [1]}], not_checked: ['x'],
  proposer_facts: {labels: [{label: evil, classification: 'c', source: 's'}]}, actions_total: 2,
  actions: [{function: evil, selector: null, target: T, value_wei: '5', arguments: '0x12', calls: true}]};
const list = {network: 'ethereum', address: A, governor: {confirmed: false, name: evil, timelock: T, token: null, not_read: []}, proposals: [proposal], found: 1,
  read: {from_block: 100, to_block: 1000}, unread: [{}], older_before: 99, notes: ['Unconfirmed: x', evil], source: 'node', retrieved_at: 'now'};
let html = proposalsHtml(list);
assert.doesNotMatch(html, /<img/);
assert.match(html, />unconfirmed</);
assert.match(html, /blocks 910 to 950, about 8 minutes/);
assert.match(html, /changes who owns \(call 1\)/);
assert.match(html, new RegExp(`data-investigate="${T}" data-net="ethereum">Open history and trace`));
assert.match(html, /data-gov-older="99"/);
assert.match(html, /1 more calls are not shown/);
html = proposalsHtml({...list, found: 0, proposals: []});
assert.match(html, /0 proposals<\/b> found in blocks 100 to 1000\. This covers only these blocks; earlier blocks are unknown/);
html = proposalsHtml({...list, proposals: [{...proposal, indicators: []}]});
assert.match(html, /does not mean that the proposal is safe/);

const votes = {network: 'ethereum', status: 'partial', notes: ['Incomplete: only blocks 5-9', 'Voting power belongs to an address'], voters: 1, votes_read: '5', quorum: null, token_decimals: 18, token_symbol: evil,
  choices: [{choice: 'For', votes: '5', voters: 1, share: null}], contract_count: null, top_share: null, indicators: [], top_voters: [{address: A, votes: '5', share: null, facts: {labels: []}}]};
html = votesHtml(votes);
assert.doesNotMatch(html, /<img|%/);
assert.match(html, /Voters read/);
assert.match(html, /not known, because the votes were not all read/);
html = votesHtml({...votes, status: 'complete', top_share: {1: 50, 5: 90, 10: 95}});
assert.match(html, /largest voter 50% · largest 5 90% · largest 10 95%/);

const index = read('index.html'), monitoring = read('monitoring.js');
assert.match(index, /governance\.js/);
assert.match(index, /<input type="checkbox" id="mrTargetGovernance"> New DAO proposals/);
assert.match(monitoring, /governance: governanceShown && \$\('mrTargetGovernance'\)\.checked/);
assert.match(monitoring, /case 'governance_proposal_flagged'/);
console.log('governance UI checks passed');
