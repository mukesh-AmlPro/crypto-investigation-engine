// AMLPro: investigation playbooks page.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let current = null;
  let listVersion = 0, selectionVersion = 0;

  function clearSelection() {
    current = null;
    selectionVersion++;
    $('pbCaseRow').classList.add('hidden');
    $('pbAdd').disabled = true;
    $('pbMessage').classList.add('hidden');
    $('pbDetail').innerHTML = '';
  }
  const list = items => '<ul style="margin:6px 0 10px 18px;padding:0">' + items.map(i => `<li>${e(i)}</li>`).join('') + '</ul>';

  const TYPOLOGY_LIBRARY = [
  {
    "id": "scam-network",
    "title": "Scam network: shared destinations",
    "scope": "Trace-based investigation heuristic; shared destinations are not identity links.",
    "methodology": "scam-network-0.1",
    "counterexample": "Two paths from the same victim wallet reach one address. Without a second victim wallet reaching it, the address does not qualify as a shared destination.",
    "rule": "For 2–10 victim wallets on one network, AMLPro forward-traces each and reports a destination reached by two or more victims with each observed path. Confidence is Medium only for an unlabelled first-hop destination reached by at least three victims; otherwise Low. Labelled services remain Low.",
    "example": "Synthetic / illustrative only: two victim-provided traces reach the same address through recorded transaction paths. Review every path and source; the overlap does not establish that the victims or destination share an owner.",
    "limitations": [
      "Exchange, bridge, DeFi, custodian and merchant addresses may serve unrelated users.",
      "Trace truncation, provider history gaps and failed retrievals can hide paths.",
      "Shared destinations or payout patterns do not prove common ownership or intent."
    ],
    "sourceLabel": "docs/SCAM_NETWORK.md · scam-network-0.1",
    "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/docs/SCAM_NETWORK.md"
  },
  {
    "id": "ransomware",
    "title": "Ransomware payment workflow",
    "scope": "Investigation workflow only; AMLPro has no dedicated ransomware detector.",
    "methodology": "playbook: ransomware",
    "counterexample": "The transaction shows a different recipient from the ransom note. Record the mismatch and verify the network and payment details before linking the transfer to the demand.",
    "rule": "Screen the supplied ransom addresses against sanctions data. Trace the payment forward 2–4 hops and review consolidation, exchange deposits, mixers and bridges. Preserve the payment transaction, screening result with dataset version and trace report. Behavioural indicators are not a ransomware classification.",
    "example": "Synthetic / illustrative only: an investigator receives a payment hash and a ransom-note address, verifies the transaction, screens the address against the current sanctions snapshot and traces the observed recipient path.",
    "limitations": [
      "A supplied address or note is an investigative lead, not proof of operator identity.",
      "Sanctions conclusions require an exact supported list match and fresh data.",
      "Provider coverage, internal transfers and historical indexing may be incomplete."
    ],
    "sourceLabel": "backend/app/intel/playbooks.py · ransomware playbook",
    "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/playbooks.py"
  },
  {
    "id": "possible-layering",
    "title": "Possible layering pattern",
    "scope": "Combination indicator over the retrieved wallet sample; analyst review required.",
    "methodology": "behaviour-0.1",
    "counterexample": "Two qualifying rapid transfers occur in a sample with no qualifying split. Rapid movement alone does not trigger possible layering.",
    "rule": "possible_layering triggers only when both rapid_movement and splitting trigger in the same sample. Rapid movement requires at least two same-asset incoming/outgoing pairs where at least 90% moves out within 60 minutes. Splitting requires at least five distinct recipients in one transaction, or at least five distinct recipients within 60 minutes after an incoming transfer.",
    "example": "Synthetic / illustrative only: a sample contains two same-asset in/out pairs meeting the 90%/60-minute rule and separately contains a five-recipient split. The combined indicator is a lead to review, not a finding of wrongdoing.",
    "limitations": [
      "Computed only over retrieved, dated transfers; incomplete history can change results.",
      "Exchanges, payroll and DeFi can create similar patterns.",
      "The rule does not infer identity, intent or criminality; analysts must review transactions and alternatives."
    ],
    "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.1",
    "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
  },
  {
    "id": "recipient-splitting",
    "counterexample": "Five outgoing payments reach only four distinct addresses in the entire sample. Repeated payments to one address do not increase the recipient count.",
    "title": "Recipient splitting (structuring-like pattern)",
    "scope": "Transfer-pattern heuristic only; it is not a legal or regulatory structuring classification.",
    "methodology": "behaviour-0.1 · splitting",
    "rule": "The splitting indicator triggers for an outgoing transaction with at least five distinct recipients, or at least five distinct outgoing recipients within 60 minutes after an incoming transfer.",
    "example": "Synthetic / illustrative only: one observed outgoing transaction in a retrieved sample reaches five distinct recipient addresses. This describes the rule mechanics and is not a real wallet finding.",
    "limitations": [
      "A recipient count alone does not establish concealment, intent or a legal threshold.",
      "Legitimate payroll, exchange operations, treasury and DeFi activity can match the pattern.",
      "Only the retrieved sample is evaluated; review exact transactions, timestamps, assets and coverage."
    ],
    "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.1",
    "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
  }
];

  function typologyHtml(item) {
    const lines = values => '<ul>' + (values || []).map(value => '<li>' + e(value) + '</li>').join('') + '</ul>';
    const source = String(item.sourceUrl || '').startsWith('https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/')
      ? '<a href="' + e(item.sourceUrl) + '" target="_blank" rel="noopener noreferrer">' + e(item.sourceLabel) + '</a>'
      : e(item.sourceLabel || 'Source unavailable');
    return '<h2 style="margin-top:0">' + e(item.title) + '</h2>' +
      '<p class="notice">' + e(item.scope) + '</p>' +
      '<p><b>Rule or workflow</b></p><p>' + e(item.rule) + '</p>' +
      '<p><b>Example</b></p><p>' + e(item.example) + '</p>' +
      '<p><b>Counterexample (illustrative)</b></p><p>' + e(item.counterexample) + '</p>' +
      '<p><b>Known limitations</b></p>' + lines(item.limitations) +
      '<p><b>Method and source</b></p><p class="hint">' + e(item.methodology) + ' · ' + source + '</p>' +
      '<p class="hint">These patterns and workflows are leads for human investigation. They do not establish identity, ownership, intent or guilt.</p>';
  }
  function renderTypologyList() {
    $('pbList').innerHTML = TYPOLOGY_LIBRARY.map(item => '<button class="btn secondary" type="button" data-typology="' + e(item.id) +
      '" style="text-align:left"><b>' + e(item.title) + '</b><br><span class="hint">' + e(item.scope) + '</span></button>').join('');
    $('pbDetail').innerHTML = '<p class="hint">Choose a typology to review its rule or workflow, examples, source and limitations. No live wallet is analysed here.</p>';
    $('pbCaseRow').classList.add('hidden');
    $('pbMessage').classList.add('hidden');
  }
  function ensureModeControls() {
    if ($('pbPlaybookMode')) return;
    const listBox = $('pbList'), host = listBox && listBox.parentElement;
    if (!host) return;
    const row = document.createElement('div'); row.className = 'formrow mb';
    row.innerHTML = '<button id="pbPlaybookMode" class="btn secondary" type="button" aria-pressed="true">Investigation workflows</button>' +
      '<button id="pbTypologyMode" class="btn secondary" type="button" aria-pressed="false">Typology library</button>';
    host.insertBefore(row, listBox);
    $('pbPlaybookMode').addEventListener('click', () => setMode('playbooks'));
    $('pbTypologyMode').addEventListener('click', () => setMode('typologies'));
  }
  function setMode(mode) {
    ensureModeControls();
    const typologies = mode === 'typologies';
    $('pbPlaybookMode').setAttribute('aria-pressed', String(!typologies));
    $('pbTypologyMode').setAttribute('aria-pressed', String(typologies));
    listVersion++;
    clearSelection();
    if (typologies) renderTypologyList();
    else loadList();
  }

  async function loadList() {
    const version = ++listVersion;
    try {
      if ($('pbTypologyMode') && $('pbTypologyMode').getAttribute('aria-pressed') === 'true') return;
      const d = await api('/api/v1/intel/playbooks');
      if (version !== listVersion) return;
      $('pbList').innerHTML = d.items.map(p => `<button class="btn secondary" type="button" data-pb="${e(p.id)}" style="text-align:left">` +
        `<b>${e(p.title)}</b><br><span class="hint">${e(p.objective)}</span></button>`).join('');
    } catch (err) { if (version === listVersion) $('pbList').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function show(id) {
    clearSelection();
    const version = selectionVersion;
    try {
      if ($('pbTypologyMode') && $('pbTypologyMode').getAttribute('aria-pressed') === 'true') return;
      const p = await api('/api/v1/intel/playbooks/' + encodeURIComponent(id));
      if (version !== selectionVersion) return;
      $('pbDetail').innerHTML = `<h2 style="margin-top:0">${e(p.title)}</h2><p><b>Objective:</b> ${e(p.objective)}</p>` +
        `<p><b>Required information</b></p>${list(p.required_information)}` +
        `<p><b>Suggested workflow</b></p><ol style="margin:6px 0 10px 18px;padding:0">${p.workflow.map(w => `<li>${e(w)}</li>`).join('')}</ol>` +
        `<p><b>Relevant AMLPro tools:</b> ${e(p.relevant_tools.join(', '))}</p>` +
        `<p><b>Evidence checklist</b></p>${list(p.evidence_checklist)}` +
        `<p><b>Known limitations</b></p>${list(p.known_limitations)}` +
        `<p><b>Final findings section</b></p>${list(p.findings_template)}`;
      const cases = await api('/api/v1/cases?limit=200');
      if (version !== selectionVersion) return;
      const open = cases.items.filter(c => c.status !== 'closed');
      $('pbCase').innerHTML = open.length ? open.map(c => `<option value="${e(c.id)}">${e(c.id)} · ${e(c.title)}</option>`).join('')
        : '<option value="">No open cases — create one under Cases</option>';
      current = p;
      $('pbCaseRow').classList.remove('hidden');
      $('pbAdd').disabled = !open.length;
    } catch (err) { if (version === selectionVersion) $('pbDetail').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function addToCase() {
    const caseId = $('pbCase').value, button = $('pbAdd'), playbook = current;
    if (!playbook || !caseId || button.disabled) return;
    button.disabled = true;
    try {
      await api(`/api/v1/intel/playbooks/${encodeURIComponent(playbook.id)}/cases/${encodeURIComponent(caseId)}`, {method: 'POST'});
      if (current === playbook) msg($('pbMessage'), `The ${playbook.title} checklist was added to case ${caseId} as a note.`, 'success');
    } catch (err) {
      if (current === playbook) msg($('pbMessage'), err.message, 'error');
    } finally {
      if (current === playbook) button.disabled = false;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    ensureModeControls();
    $('pbList').addEventListener('click', ev => {
      const t = ev.target.closest('[data-typology]');
      if (t) { const item = TYPOLOGY_LIBRARY.find(x => x.id === t.dataset.typology); if (item) $('pbDetail').innerHTML = typologyHtml(item); return; }
      const b = ev.target.closest('[data-pb]'); if (b) show(b.dataset.pb);
    });
    $('pbAdd').addEventListener('click', addToCase);
    const onPage = () => { if ((location.hash || '').slice(1) === 'playbooks' && signedInUser) loadList(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.playbooksUx = {typologyHtml, TYPOLOGY_LIBRARY};
})();
