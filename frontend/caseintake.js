'use strict';
// Case intake on the Cases page (Phase B A18): paste an address, hash or narrative, pick the references to link and
// open a case. The narrative is stored as an unverified analyst note; nothing in it becomes a finding.

let intakeCandidates = [];

function intakePanel() {
  return `<details class="card mt" id="ciPanel"><summary><b>Start a case from pasted text</b> ` +
    `<span class="hint">address, transaction hash or a short narrative</span></summary>` +
    `<label style="display:grid;gap:6px" class="mt">Text<textarea class="field" id="ciText" rows="5" maxlength="20000" ` +
    `style="width:100%;box-sizing:border-box" spellcheck="false"></textarea></label>` +
    `<div class="formrow mt"><button class="btn secondary" type="button" id="ciPreview">Find references</button></div>` +
    `<div id="ciCandidates" class="mt"></div>` +
    `<div class="formrow mt"><input class="field" id="ciTitle" placeholder="Case title" minlength="3" maxlength="180" style="flex:1;min-width:0">` +
    `<select class="field" id="ciPriority" aria-label="Priority"><option value="low">Low</option><option value="medium" selected>Medium</option>` +
    `<option value="high">High</option><option value="critical">Critical</option></select>` +
    `<button class="btn" type="button" id="ciCreate">Create case</button></div>` +
    `<div id="ciMessage" class="mt" role="status" aria-live="polite"></div>` +
    `<p class="hint">References are recognised by format only. The text is kept as an unverified note; claims in it are not findings.</p></details>`;
}

function intakeCandidatesHtml(out) {
  if (!out.candidates.length) return '<p class="hint">No address or transaction hash formats were found.</p>';
  return out.candidates.map((c, i) =>
    `<div class="formrow"><label class="hint"><input type="checkbox" data-ci="${i}" checked> ` +
    `${escapeHtml(c.kind === 'wallet' ? 'Wallet' : 'Transaction')} <span class="mono">${escapeHtml(c.reference)}</span></label>` +
    `<select class="field" data-ci-net="${i}" aria-label="Network for ${escapeHtml(c.reference)}">` +
    c.networks.map(n => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join('') + `</select></div>`).join('') +
    (out.truncated ? '<p class="hint">Only the first 50 references are listed.</p>' : '') +
    `<p class="hint">${escapeHtml(out.note)}</p>`;
}

async function previewIntake() {
  const text = $('ciText').value;
  if (!text.trim()) { $('ciMessage').innerHTML = '<div class="message error">Paste some text first.</div>'; return; }
  try {
    const out = await api('/api/v1/case-intake/preview', {method: 'POST', body: JSON.stringify({text})});
    intakeCandidates = out.candidates;
    $('ciCandidates').innerHTML = intakeCandidatesHtml(out);
    $('ciMessage').innerHTML = '';
  } catch (err) {
    $('ciMessage').innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>`;
  }
}

function intakeSelections(root) {
  return intakeCandidates.map((c, i) => {
    const box = root.querySelector(`[data-ci="${i}"]`);
    const net = root.querySelector(`[data-ci-net="${i}"]`);
    return box && box.checked ? {kind: c.kind, network: net ? net.value : c.networks[0], reference: c.reference} : null;
  }).filter(Boolean);
}

async function createIntakeCase() {
  const payload = {title: $('ciTitle').value.trim(), text: $('ciText').value, priority: $('ciPriority').value,
    selections: intakeSelections($('ciCandidates'))};
  if (payload.title.length < 3) { $('ciMessage').innerHTML = '<div class="message error">Give the case a title (3+ characters).</div>'; return; }
  try {
    const out = await api('/api/v1/case-intake/case', {method: 'POST', body: JSON.stringify(payload)});
    $('ciMessage').innerHTML = `<div class="message success">Created ${escapeHtml(out.case.id)} with ${escapeHtml(out.links.length)} linked reference(s).</div>`;
    if (typeof refreshCases === 'function') await refreshCases();
    if (typeof openCase === 'function') await openCase(out.case.id);
  } catch (err) {
    $('ciMessage').innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>`;
  }
}

const CROSS_CASE_PAGE_SIZE = 25;
const CROSS_CASE_CONCURRENCY = 4;
let crossCaseState = {offset: 0, total: 0, records: [], failures: 0, loaded: false, busy: false, error: ''};

function crossCasePanel() {
  return '<details class="card mt" id="ccxPanel"><summary><b>Cross-case wallet references</b> ' +
    '<span class="hint">Compare wallet references in cases visible to you</span></summary>' +
    '<p class="hint mt">The server filters the case list by tenant and your owner, assignment, or reviewer access. Each case-link request checks access again. A repeated wallet reference is only a record co-occurrence; it does not establish shared ownership, identity, control, or wrongdoing.</p>' +
    '<div class="formrow mt"><button class="btn secondary" type="button" id="ccxLoad">Load visible case references</button>' +
    '<button class="btn secondary hidden" type="button" id="ccxMore">Load next page</button></div>' +
    '<div id="ccxResults" class="mt" aria-live="polite"><div class="empty">Load visible cases to compare their subject and linked wallet references.</div></div></details>';
}

function crossCaseWalletKey(network, address) {
  const net = String(network || '').trim().toLowerCase();
  const value = String(address || '').trim();
  if (!net || !value) return null;
  const descriptor = typeof NETS !== 'undefined' && Array.isArray(NETS)
    ? NETS.find(item => String(item.id || '').toLowerCase() === net) : null;
  return net + ':' + (descriptor && descriptor.family === 'EVM' ? value.toLowerCase() : value);
}

function crossCaseGroups(records) {
  const groups = new Map();
  (records || []).forEach(record => {
    const c = record && record.case;
    const caseId = c && String(c.id || '').trim();
    if (!caseId) return;
    (record.wallets || []).forEach(wallet => {
      const key = crossCaseWalletKey(wallet.network, wallet.address);
      if (!key) return;
      if (!groups.has(key)) groups.set(key, {network: wallet.network, address: wallet.address, cases: new Map()});
      const group = groups.get(key);
      if (!group.cases.has(caseId)) group.cases.set(caseId, {case: c, references: new Set()});
      group.cases.get(caseId).references.add(wallet.reference_type || 'linked wallet');
    });
  });
  return Array.from(groups.values()).filter(group => group.cases.size > 1)
    .sort((a, b) => b.cases.size - a.cases.size || a.network.localeCompare(b.network) || a.address.localeCompare(b.address));
}

function crossCaseHtml(state) {
  if (state.error) {
    const error = '<div class="message error">' + escapeHtml(state.error) + '</div>';
    return (state.records || []).length ? error + crossCaseHtml(Object.assign({}, state, {error: ''})) : error;
  }
  const records = state.records || [];
  const groups = crossCaseGroups(records);
  const loaded = records.length;
  const total = Number.isFinite(Number(state.total)) ? Number(state.total) : loaded;
  let html = '<p class="hint">Loaded ' + loaded + ' of ' + total + ' case(s) visible to your account. ' +
    (state.offset < total ? 'Results cover only loaded pages; load the next page to expand coverage.' : 'All visible case-list pages have been checked.') + '</p>';
  if (state.failures) html += '<p class="message">Wallet links could not be read for ' + state.failures +
    ' visible case(s); results may be incomplete. The server did not return those case links.</p>';
  if (!loaded && total === 0) return html + '<div class="empty">No cases are visible to your account.</div>';
  if (!groups.length) return html + '<div class="empty">No repeated wallet references found in the visible cases loaded.</div>';
  html += groups.map(group => {
    const entries = Array.from(group.cases.values());
    const others = Math.max(0, entries.length - 1);
    const cases = entries.map(item => {
      const c = item.case;
      const refs = Array.from(item.references).map(escapeHtml).join(', ');
      return '<li><b>' + escapeHtml(c.id) + '</b> · ' + escapeHtml(c.title || 'Untitled case') +
        ' <span class="hint">(' + refs + ')</span> ' +
        '<button class="btn secondary" type="button" data-ccx-open="' + escapeHtml(c.id) + '">Open case</button></li>';
    }).join('');
    const address = typeof addrLink === 'function' ? addrLink(group.network, group.address, group.address) : escapeHtml(group.address);
    return '<details class="ind"><summary>' + address + ' · ' + escapeHtml(group.network) +
      ' · seen in ' + others + ' other visible case(s)</summary><ul class="mt">' + cases + '</ul></details>';
  }).join('');
  return html;
}

async function loadCrossCaseRecords(apiCall, offset) {
  const page = await apiCall('/api/v1/cases?limit=' + CROSS_CASE_PAGE_SIZE + '&offset=' + offset);
  if (!page || !Array.isArray(page.items)) throw new Error('The visible case list could not be loaded.');
  const rows = page.items;
  const records = new Array(rows.length);
  let failures = 0, next = 0;
  const worker = async () => {
    while (true) {
      const index = next++;
      if (index >= rows.length) return;
      const c = rows[index];
      const wallets = [];
      if (c && c.network && c.subject_address) wallets.push({
        network: c.network, address: c.subject_address, reference_type: 'case subject'
      });
      if (!c || !c.id) { failures++; records[index] = {case: c || {}, wallets}; continue; }
      try {
        const linked = await apiCall('/api/v1/cases/' + encodeURIComponent(c.id) + '/links');
        if (!linked || !Array.isArray(linked.items)) failures++;
        else linked.items.filter(item => item && item.kind === 'wallet' && item.network && item.reference)
          .forEach(item => wallets.push({network: item.network, address: item.reference, reference_type: 'linked wallet'}));
      } catch (_) { failures++; }
      records[index] = {case: c, wallets};
    }
  };
  const workerCount = Math.min(CROSS_CASE_CONCURRENCY, rows.length);
  await Promise.all(Array.from({length: workerCount}, worker));
  return {
    records: records.filter(Boolean),
    total: Number.isFinite(Number(page.total)) ? Number(page.total) : rows.length,
    caseCount: rows.length,
    failures,
    nextOffset: offset + rows.length
  };
}

async function loadCrossCasePage(reset) {
  if (crossCaseState.busy) return;
  if (reset) crossCaseState = {offset: 0, total: 0, records: [], failures: 0, loaded: false, busy: false, error: ''};
  crossCaseState.busy = true;
  crossCaseState.error = '';
  const result = document.getElementById('ccxResults');
  const loadButton = document.getElementById('ccxLoad');
  const moreButton = document.getElementById('ccxMore');
  if (loadButton) loadButton.disabled = true;
  if (moreButton) moreButton.disabled = true;
  if (result) result.innerHTML = '<div class="message">Loading server-visible cases and their wallet references…</div>';
  try {
    const page = await loadCrossCaseRecords(api, crossCaseState.offset);
    crossCaseState.records = crossCaseState.records.concat(page.records);
    crossCaseState.offset = page.nextOffset;
    crossCaseState.total = page.total;
    crossCaseState.failures += page.failures;
    crossCaseState.loaded = true;
    if (result) result.innerHTML = crossCaseHtml(crossCaseState);
  } catch (err) {
    crossCaseState.error = err && err.message ? err.message : 'The visible case list could not be loaded.';
    if (result) result.innerHTML = crossCaseHtml(crossCaseState);
  } finally {
    crossCaseState.busy = false;
    if (loadButton) { loadButton.disabled = false; loadButton.textContent = crossCaseState.loaded ? 'Reload visible cases' : 'Load visible case references'; }
    if (moreButton) {
      moreButton.disabled = false;
      moreButton.classList.toggle('hidden', !crossCaseState.loaded || crossCaseState.offset >= crossCaseState.total || crossCaseState.offset === 0);
    }
  }
}

globalThis.caseCrossReferenceUx = {
  pageSize: CROSS_CASE_PAGE_SIZE, concurrency: CROSS_CASE_CONCURRENCY,
  panel: crossCasePanel, walletKey: crossCaseWalletKey, groups: crossCaseGroups,
  html: crossCaseHtml, load: loadCrossCaseRecords
};

document.addEventListener('DOMContentLoaded', () => {
  const cases = document.getElementById('casesCard');
  if (!cases) return;
  if (!document.getElementById('ciPanel')) {
    const head = cases.querySelector('.sectionhead');
    (head || cases).insertAdjacentHTML('afterend', intakePanel());
  }
  const intake = document.getElementById('ciPanel');
  if (intake && !document.getElementById('ccxPanel')) intake.insertAdjacentHTML('afterend', crossCasePanel());
  if (document.getElementById('ciPreview')) $('ciPreview').addEventListener('click', previewIntake);
  if (document.getElementById('ciCreate')) $('ciCreate').addEventListener('click', createIntakeCase);
  if (document.getElementById('ccxLoad')) $('ccxLoad').addEventListener('click', () => loadCrossCasePage(true));
  if (document.getElementById('ccxMore')) $('ccxMore').addEventListener('click', () => loadCrossCasePage(false));
  const ccxPanel = document.getElementById('ccxPanel');
  if (ccxPanel) ccxPanel.addEventListener('click', ev => {
    const button = ev.target.closest('[data-ccx-open]');
    if (!button) return;
    location.hash = '#cases';
    if (typeof openCase === 'function') openCase(button.dataset.ccxOpen);
  });
});
