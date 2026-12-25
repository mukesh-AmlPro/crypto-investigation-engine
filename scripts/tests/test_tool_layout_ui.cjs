// S12.21: parts of long pages as tabs, and the other shared parts of the eight tools. TEST FIXTURE data only.
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const front = path.join(__dirname, '../../frontend'), read = f => fs.readFileSync(path.join(front, f), 'utf8'), index = read('index.html');
const scripts = fs.readdirSync(front).filter(f => f.endsWith('.js') && f !== 'pagetabs.js').map(read).join('\n');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const evil = '<img src=x onerror=alert(1)>', safe = h => { assert.doesNotMatch(h, /<img/); assert.doesNotMatch(h, /undefined|NaN|\[object/); return h; };
const ctx = vm.createContext({escapeHtml, fmtTime: v => 'T' + v, short: v => String(v).slice(0, 6), addrLink: (n, a) => `<button data-n="${n}">${escapeHtml(a)}</button>`, badgeClass: b => 'badge b-' + b, document: {addEventListener() {}}});
for (const f of ['pagetabs.js', 'caseworkspace.js']) vm.runInContext(read(f), ctx);
const {GROUPS, navHtml} = ctx.pageTabs;

test('every part of a tab group exists, stands on its page and is in one part only', () => {
  const seen = new Map();
  for (const [group, g] of Object.entries(GROUPS)) {
    assert.ok(index.includes(`data-page="${g.page}"`) || scripts.includes(`data-page="${g.page}"`) || scripts.includes(`dataset.page = '${g.page}'`), group);
    assert.ok(g.label && Object.keys(g.tabs).length >= 2, group);
    for (const [key, [name, wanted, go]] of Object.entries(g.tabs)) {
      assert.match(name, /^[A-Z]/); assert.ok(go ? GROUPS[go[0]].tabs[go[1]] && !wanted.length : wanted.length, `${group}:${key}`);
      for (const sel of wanted) {
        assert.ok(!seen.has(sel), `${sel} is in ${seen.get(sel)} and ${group}:${key}`); seen.set(sel, `${group}:${key}`);
        for (const [, id] of sel.matchAll(/#([\w-]+)/g)) assert.ok(id.startsWith('dash-') || index.includes(`id="${id}"`) || scripts.includes(id) || scripts.includes(id.replace(/Card$/, "")), id);
        for (const [, role] of sel.matchAll(/data-role="([\w-]+)"/g)) assert.ok(scripts.includes(`role = '${role}'`) || scripts.includes(`data-role="${role}"`), role);
      }
    }
  }
});

test('the row of tabs marks one part, shows counts, leaves out a part without a name and escapes', () => {
  const html = navHtml('watchlist', 'alerts', {alerts: 5});
  assert.equal((html.match(/aria-current="true"/g) || []).length, 1);
  assert.match(html, /data-pt-tab="alerts" class="active" aria-current="true">Alerts <span class="ds-count">5<\/span>/);
  ctx.pageTabs.label('casesView', 'one', '');
  assert.doesNotMatch(navHtml('casesView', 'list'), /data-pt-tab="one"/);
  ctx.pageTabs.label('casesView', 'one', evil);
  assert.match(safe(navHtml('casesView', 'one')), /data-pt-tab="one"/);
});

test('a hidden part is opened from the inside out', () => {
  const part = pt => ({dataset: {pt}, classList: {remove() {}}}), outer = part('casesView:one'), inner = part('case:report');
  const el = {closest: () => ctx.pageTabs.current('case') !== 'report' ? inner : ctx.pageTabs.current('casesView') !== 'one' ? outer : null};
  ctx.pageTabs.show('casesView', 'list'); ctx.pageTabs.show('case', 'notes');
  ctx.pageTabs.reveal(el);
  assert.equal(ctx.pageTabs.current('case'), 'report'); assert.equal(ctx.pageTabs.current('casesView'), 'one');
  ctx.pageTabs.show('case', 'no such part'); assert.equal(ctx.pageTabs.current('case'), 'report');
});

test('the strip of a case says what is not known', () => {
  const c = {priority: 'high', assigned_to: evil, subject_address: evil, network: 'x', evidence_files: [{}, {deleted_at: 'now'}], evidence: [{}, {}], updated_at: 'u'}, net = () => undefined;
  const html = safe(ctx.caseWorkspaceUi.stripHtml(c, [{status: 'open', due_date: '2026-02-01', title: evil}, {status: 'open', due_date: '2026-01-01', title: 'first', overdue: true}, {status: 'done', due_date: '2025-01-01', title: 'old'}], net));
  assert.match(html, /1 file, 2 references/); assert.match(html, /<small>Open tasks<\/small><b>2</); assert.match(html, /2026-01-01 <span class="badge b-bad">overdue<\/span><br><small>first/);
  assert.match(ctx.caseWorkspaceUi.stripHtml({}, null, net), /not loaded/); assert.match(safe(ctx.caseWorkspaceUi.stripHtml({updated_at: "u"}, [], net)), /nobody.*not set.*none set/s);
  assert.match(ctx.caseWorkspaceUi.actionsHtml({can_edit: true, subject_address: 'a'}), /caseNote[\s\S]*evidenceFile[\s\S]*data-case-canvas[\s\S]*Create report/);
  assert.doesNotMatch(ctx.caseWorkspaceUi.actionsHtml({can_edit: false}), /caseNote|evidenceFile|data-case-canvas/);
});

test('signatures: only current owners count, and what is missing is named', () => {
  vm.runInContext(read('safe.js'), ctx);
  const f = ctx.safeApprovalsHtml, c = {threshold: 3, owners: ['0xAA', '0xBB', '0xCC', '0xDD']}, sig = (owner, at) => ({owner, submitted_at: at});
  let html = safe(f({state: 'proposed', confirmations: [sig('0xbb', '2'), sig('0xaa', '1'), sig('0xee', '0'), sig('0xaa', '3')], confirmations_required: 2}, c));
  assert.match(html, /<b>2 of 3<\/b>/); assert.equal((html.match(/class="on"/g) || []).length, 2); assert.equal((html.match(/does not count/g) || []).length, 2); assert.match(html, /1 more needed/); assert.match(html, /not signed yet: 0xcc, 0xdd/);
  html = safe(f({state: 'executed_success', confirmations: [sig(evil, null)], confirmations_required: null}, c));
  assert.match(html, /1 of unknown/); assert.match(html, /time not given/); assert.doesNotMatch(html, /more needed/);
  assert.match(f({state: 'proposed', confirmations: [], confirmations_required: 1}, {threshold: 1, owners: []}), /<b>0 of 1<\/b>[\s\S]*1 more needed/);
});

test('the parts of the score add up, what was not judged is named, and unknown exposure is grey', () => {
  vm.runInContext(read('riskviz.js'), ctx);
  const {waterfall, exposure} = ctx.riskViz, f = (factor, weight, score, available = true) => ({factor, weight, score, available, contribution: available ? weight * score / 100 : null});
  let html = safe(waterfall({score: 30, factors: [f('sanctions', 25, 0), f('exposure', 20, 60), f(evil, 10, 100), f('behaviour', 45, 0, false)]}));
  assert.match(html, /Exposure<\/span>[\s\S]*\+21\.8[\s\S]*\+18\.2[\s\S]*Rounding and rules[\s\S]*-10[\s\S]*<b>30<\/b> of 100/); assert.match(html, /Not judged: Behaviour/); assert.match(html, /Adds nothing: Sanctions/);
  html = waterfall({score: 60, factors: [f('exposure', 100, 20)]});
  assert.match(html, /Minimum rule<\/span><div class="ds-bar-track"><div class="ds-bar-fill" style="margin-left:20%;width:40%/); assert.match(html, /A minimum rule raised the result/);
  assert.equal(waterfall({score: null, factors: [f('exposure', 20, 60)]}), ''); assert.equal(waterfall({score: 0, factors: []}), '');
  html = safe(exposure({source_of_funds: {[evil]: {transfers: 2, by_category: {unknown: {share_pct: '60'}, [evil]: {share_pct: 10}, scam: {share_pct: 30}, exchange: {share_pct: null}}}}, use_of_funds: {}}));
  assert.ok(html.indexOf('#f6a36a') < html.indexOf('#6b6f78')); assert.doesNotMatch(html, /exchange/); assert.match(html, /<i style="background:#6b6f78"><\/i>unknown/);
  assert.equal(exposure(null), '');
});

test('the scripts are loaded once and in the order that they need', () => {
  for (const f of ['pagetabs.js', 'caseworkspace.js']) assert.equal(index.split(`src="${f}"`).length, 2, f);
  for (const f of ['pagetabs.js', 'casereport.js', 'case-members.js', 'casesummary.js', 'casecustody.js']) assert.ok(index.indexOf(`src="${f}"`) < index.indexOf('src="caseworkspace.js"'), f);
});
