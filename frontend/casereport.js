// AMLPro: case links, typed findings, final decision and case report (case detail panel).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let decisionsLoaded = false;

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
      $('cdCurrent').textContent = c.final_decision ? `${c.final_decision} — by ${c.decision_by}, ${fmtTime(c.decision_at)}` : 'Not recorded';
    } catch (err) { $('clTable').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function act(fn, okText) {
    try { await fn(); if (okText) notify(okText, 'success'); await openCase(selectedCaseId); }
    catch (err) { notify(err.message, 'error'); }
  }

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
    const methodologyLink = document.createElement('a');
    methodologyLink.href = '/dashboard/methodology.html#how-to-read';
    methodologyLink.target = '_blank';
    methodologyLink.rel = 'noopener noreferrer';
    methodologyLink.className = 'btn secondary';
    methodologyLink.textContent = 'How to read this report';
    methodologyLink.setAttribute('aria-label', 'Open AMLPro methodology and how to read findings');
    $('crPdf').parentElement.appendChild(methodologyLink);
  });
})();
