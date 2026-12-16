// AMLPro: case links, typed findings, final decision and case report (case detail panel).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let decisionsLoaded = false;

  function renderRiskHistory(result) {
    const groups = Array.isArray(result && result.items) ? result.items : [];
    if (!groups.length) return '<p class="hint">No saved risk assessments are linked to this case. This is not evidence that the linked subjects were never assessed.</p>';
    const sections = groups.map(group => {
      group = group && typeof group === 'object' ? group : {};
      const history = group.history && typeof group.history === 'object' ? group.history : {};
      if (!Array.isArray(history.items)) {
        return `<p class="message error">History unavailable for ${e(group.network)} ${e(group.subject_id)}: ${e(history.detail || 'No valid history response.')}</p>`;
      }
      const entries = history.items.map(item => {
        item = item && typeof item === 'object' ? item : {};
        return `<li><b>${e(item.created_at)}</b> | ${e(item.band)} | score ${e(item.score)} | ${e(item.methodology_version)}<br><span class="hint">${e(JSON.stringify(item.changes_from_previous || 'No previous saved assessment.'))}</span></li>`;
      }).join('');
      return `<details class="mt"><summary>${e(group.link_kind)} | ${e(group.network)} | ${e(group.subject_id)} | ${history.items.length} saved assessment(s)</summary><ol>${entries || '<li class="hint">No history has been recorded for this linked subject.</li>'}</ol></details>`;
    }).join('');
    return (result.truncated === true ? '<p class="notice">Only the first 25 wallet/transaction links are shown.</p>' : '') +
      sections + '<p class="hint">' + e(result.note || 'Case-linked histories are not a composite case risk score.') + '</p>';
  }

  async function loadExtras(id) {
    try {
      const [links, c] = await Promise.all([api(`/api/v1/cases/${encodeURIComponent(id)}/links`), api('/api/v1/cases/' + encodeURIComponent(id))]);
      if (selectedCaseId !== id) return;
      for (const formId of ['clForm', 'cfForm', 'cdForm']) {
        for (const control of $(formId).elements) control.disabled = c.can_edit === false;
      }
      if ($('clKind').value === 'investigation') $('clNet').disabled = true;
      if (!decisionsLoaded) { $('cdDecision').innerHTML = links.decisions.map(d => `<option>${e(d)}</option>`).join(''); decisionsLoaded = true; }
      if (!$('clNet').options.length && typeof NETS !== 'undefined') fillNetworkSelect('clNet', false);
      $('clTable').innerHTML = table(['Type', 'Network', 'Reference', 'Note', 'Added by', ''], links.items.map(l => [e(l.kind), e(l.network ? netName(l.network) : '—'),
        l.kind === 'wallet' ? addrLink(l.network, l.reference, l.reference) : l.kind === 'transaction' ? txLink(l.network, l.reference) : `<span class="mono">${e(l.reference)}</span>`,
        e(l.note || '—'), e(l.added_by) + `<br><span class="hint">${e(fmtTime(l.added_at))}</span>`,
        c.can_edit === false ? '' : `<button class="btn secondary" type="button" data-clrm="${e(l.id)}">Remove</button>`]));
      const riskPanel = $('caseRiskHistory');
      if (riskPanel) {
        riskPanel.innerHTML = '<p class="hint">Loading saved histories for linked wallets and transactions?</p>';
        try {
          const saved = await api(`/api/v1/risk-rules/history/case/${encodeURIComponent(id)}/history`);
          if (selectedCaseId === id) riskPanel.innerHTML = renderRiskHistory(saved);
        } catch (err) {
          if (selectedCaseId === id) riskPanel.innerHTML = `<p class="message error">Risk history unavailable: ${e(err.message)}</p>`;
        }
      }
      $('cdCurrent').textContent = c.final_decision ? `${c.final_decision} — by ${c.decision_by}, ${fmtTime(c.decision_at)}` : 'Not recorded';
    } catch (err) { $('clTable').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function act(fn, okText) {
    try { await fn(); if (okText) notify(okText, 'success'); await openCase(selectedCaseId); }
    catch (err) { notify(err.message, 'error'); }
  }

  globalThis.caseReportUi = {renderRiskHistory};
  document.addEventListener('DOMContentLoaded', () => {
    const original = openCase;
    openCase = async function (id) { await original(id); if (selectedCaseId) await loadExtras(selectedCaseId); };
    $('clKind').addEventListener('change', () => { $('clNet').disabled = $('clKind').value === 'investigation'; });
    $('clForm').addEventListener('submit', ev => { ev.preventDefault(); act(() => api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/links`, {method: 'POST',
      body: JSON.stringify({kind: $('clKind').value, network: $('clKind').value === 'investigation' ? '' : $('clNet').value, reference: $('clRef').value.trim(), note: $('clNote').value})}),
      'Linked to the case').then(() => { $('clRef').value = ''; $('clNote').value = ''; }); });
    $('clTable').addEventListener('click', ev => { const b = ev.target.closest('[data-clrm]'); if (b) act(() => api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/links/${b.dataset.clrm}`, {method: 'DELETE'})); });
    $('cfForm').addEventListener('submit', ev => { ev.preventDefault(); act(() => api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/findings`, {method: 'POST',
      body: JSON.stringify({kind: $('cfKind').value, body: $('cfBody').value})}), 'Finding added').then(() => { $('cfBody').value = ''; }); });
    $('cdForm').addEventListener('submit', ev => { ev.preventDefault(); act(() => api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/decision`, {method: 'POST',
      body: JSON.stringify({decision: $('cdDecision').value, rationale: $('cdRationale').value})}), 'Decision recorded'); });
    $('crPdf').addEventListener('click', () => downloadGet(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/report?format=pdf`, `case-report-${selectedCaseId}.pdf`).catch(err => notify(err.message, 'error')));
    $('crStr').addEventListener('click', () => downloadGet(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/report?format=str-facts`, `str-facts-${selectedCaseId}.md`).catch(err => notify(err.message, 'error')));
    $('crJson').addEventListener('click', () => downloadGet(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/report?format=json`, `case-report-${selectedCaseId}.json`).catch(err => notify(err.message, 'error')));
  });
})();
