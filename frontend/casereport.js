// AMLPro: case links, typed findings, final decision and case report (case detail panel).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let decisionsLoaded = false;
  let openCaseResetBundle = () => {};  // a ticked box never carries over to the next case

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
        riskPanel.innerHTML = globalThis.loadingHtml?.('the saved risk history', 2) ?? '<p class=\"hint\">Loading…</p>';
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

  globalThis.caseReportUi = {ticked: b => ticked(b), renderRiskHistory, renderReportPreview: r => renderReportPreview(r)};

  function renderReportPreview(report) {
    const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
    const list = value => Array.isArray(value) ? value : [];
    const itemList = (items, render, empty) => items.length
      ? '<ul>' + items.map(render).join('') + '</ul>'
      : '<p class="hint">' + esc(empty) + '</p>';
    const c = report && report.case || {};
    const tx = list(report && report.transactions);
    const refs = list(report && report.evidence_references);
    const files = list(report && report.evidence_files);
    const investigations = list(report && report.investigations);
    const events = list(report && report.timeline);
    const limits = list(report && report.limitations);
    const findingGroups = report && report.findings && typeof report.findings === 'object' ? report.findings : {};
    const findings = Object.entries(findingGroups).flatMap(([kind, rows]) =>
      list(rows).map(row => ({kind, ...row})));
    return '<div class="formrow"><div><h4>' + esc(c.title || 'Untitled case') + '</h4><p class="hint">Report ' + esc(report.report_id || 'ID unavailable') +
      ' · generated ' + esc(report.generated_at || 'time unavailable') + ' by ' + esc(report.generated_by || 'actor unavailable') +
      ' · case ' + esc(c.id || 'ID unavailable') + '</p></div><div class="hint" style="overflow-wrap:anywhere;min-width:0">Content SHA-256: <code>' + esc(report.content_sha256 || 'unavailable') + '</code></div></div>' +
      sensitiveCheck(report && report.sensitive_information_check, esc, list) +
      '<p class="message">The report API currently has no editable executive-summary field. No summary is inferred or added by this preview.</p>' +
      '<h4>Transactions (' + tx.length + ')</h4>' + itemList(tx, row => '<li>' + esc(row.network || 'Network unavailable') + ' · <code>' + esc(row.tx_hash || 'Transaction hash unavailable') + '</code>' + (row.note ? ' · ' + esc(row.note) : '') + '</li>', 'No transactions linked to the case.') +
      '<h4>Findings (' + findings.length + ')</h4>' + itemList(findings, row => '<li><b>' + esc(row.kind) + '</b> · ' + esc(row.text || '') + ' · ' + esc(row.by || 'author unavailable') + ', ' + esc(row.at || 'time unavailable') + '</li>', 'No typed findings recorded.') +
      '<h4>Evidence references (' + refs.length + ') and files (' + files.length + ')</h4>' +
      itemList(refs, row => '<li><b>' + esc(row.type || 'Evidence') + '</b> · ' + esc(row.label || row.reference || 'Reference unavailable') + (row.description ? ' · ' + esc(row.description) : '') +
        ' · ' + esc(row.added_by || 'actor unavailable') + ', ' + esc(row.at || 'time unavailable') + '</li>', 'No evidence references recorded.') +
      (files.length ? '<ul>' + files.map(row => '<li><b>' + esc(row.name || 'File name unavailable') + '</b> · SHA-256 <code>' + esc(row.sha256 || 'unavailable') + '</code> · ' + esc(row.uploaded_by || 'actor unavailable') + ', ' + esc(row.at || 'time unavailable') + '</li>').join('') + '</ul>' : '<p class="hint">No evidence files recorded.</p>') +
      '<h4>Saved investigation snapshots (' + investigations.length + ')</h4>' + itemList(investigations, inv => '<li><b>' + esc(inv.title || inv.id || 'Saved investigation') + '</b> · ' +
        'snapshot SHA-256 <code>' + esc(inv.snapshot_sha256 || 'unavailable') + '</code>' + (inv.graph && Array.isArray(inv.graph.edges) ? ' · ' + inv.graph.edges.length + ' stored edge references' : '') + (inv.missing ? ' · unavailable' : '') + '</li>', 'No saved investigations linked.') +
      '<h4>Case events (' + events.length + ')</h4>' + itemList(events, row => '<li>' + esc(row.event_type || 'Event type unavailable') + ' · ' + esc(row.actor || 'actor unavailable') + ' · ' + esc(row.created_at || 'time unavailable') + '</li>', 'No case events returned.') +
      '<h4>Sanctions snapshot</h4><p>' + esc(report.sanctions_dataset || 'No sanctions snapshot available at report generation.') + '</p>' +
      '<h4>Limitations</h4>' + itemList(limits, value => '<li>' + esc(value) + '</li>', 'No limitations were returned.') +
      '<p class="hint">Generated from stored case data; report generation is audit logged. Previewing does not perform live blockchain lookups. Provenance fields absent from the report response remain unavailable.</p>';
  }

  // S8.19.10: released revisions of the case report and the form that releases the previewed content.
  function renderRevisions(data) {
    const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
    const rows = data && Array.isArray(data.revisions) ? data.revisions : [];
    const note = '<p class="hint">' + esc(data && data.note || '') + '</p>';
    if (!rows.length) return '<p class="hint">No revision of this report has been released yet.</p>' + note;
    const changes = r => Number(r.revision) === 1 ? 'First release'
      : r.reissue ? 'Re-issue, no case content changed'
      : (Array.isArray(r.changed_sections) && r.changed_sections.length ? r.changed_sections.map(c => esc(c.name || c.key)).join(', ') : '—');
    return '<div class="tablewrap"><table><thead><tr><th scope="col">Revision</th><th scope="col">Released</th><th scope="col">Changed sections</th><th scope="col">Change summary</th><th scope="col">Content SHA-256</th></tr></thead><tbody>' +
      rows.map(r => '<tr><td><b>' + esc(r.label) + '</b></td><td>' + esc(r.released_by) + '<br><small>' + esc(r.released_at) + '</small></td><td>' + changes(r) +
        '</td><td>' + (r.change_summary ? esc(r.change_summary) : '<span class="hint">—</span>') + '</td><td><code>' + esc(r.content_sha256) + '</code>' +
        (r.supersedes_sha256 ? '<br><small>supersedes <code>' + esc(r.supersedes_sha256) + '</code></small>' : '') + '</td></tr>').join('') +
      '</tbody></table></div>' + note;
  }

  function renderReleaseForm(report, revisionCount) {
    const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
    const next = 'R' + ((Number(revisionCount) || 0) + 1);
    return '<h4>Release as external PDF</h4><p class="hint">Releases exactly the content previewed above (SHA-256 <code>' + esc(report && report.content_sha256 || 'unavailable') +
      '</code>) as revision ' + esc(next) + '. Only the case owner or a Super Admin can release. Releasing records the revision; nothing is sent to anyone.</p>' +
      '<label for="crReleaseSummary">What changed since the last released revision' + (Number(revisionCount) ? '' : ' (not needed for the first release)') + '</label>' +
      '<textarea class="field" id="crReleaseSummary" rows="2" maxlength="1000"></textarea>' +
      '<div class="formrow"><button type="button" class="btn" id="crReleaseBtn">Release ' + esc(next) + ' (PDF)</button></div>' +
      '<h4>Released revisions</h4><div id="crRevisions" aria-live="polite"></div>';
  }

  // S1.14.01: warning before export. Samples arrive masked from the server; nothing is removed unless the investigator ticks it (S1.14).
  function sensitiveCheck(check, esc, list) {
    if (!check || typeof check !== 'object') return '<p class="hint">Sensitive information check unavailable for this report.</p>';
    const rows = list(check.findings);
    if (!rows.length) return '<p class="hint">Sensitive information check: nothing found in the analyst-written text. ' + esc(check.note || '') + '</p>';
    const high = Number(check.high_severity_count) || 0;
    return '<div class="' + (high ? 'message error' : 'notice') + '" role="alert"><b>Check before sharing: ' + esc(check.finding_count) +
      ' possible sensitive item' + (Number(check.finding_count) === 1 ? '' : 's') + (high ? ' (' + high + ' wallet secret or credential)' : '') + '.</b>' +
      '<ul style="list-style:none;padding-left:0">' + rows.map(f => '<li><label style="display:flex;gap:8px;align-items:flex-start;min-height:24px;overflow-wrap:anywhere">' + (f.id ? '<input type="checkbox" data-black-out="' + esc(f.id) + '">' : '') +
        '<span>' + esc(f.location) + ': ' + esc(f.kind) + ' <code>' + esc(f.sample) + '</code></span></label></li>').join('') + '</ul>' +
      (Number(check.finding_count) > rows.length ? '<p>' + esc(Number(check.finding_count) - rows.length) + ' more are not listed; "Black out all" covers them too.</p>' : '') +
      (rows.some(f => f.id) ? '<div class="formrow"><button type="button" class="btn secondary" data-black-out-copy="pdf">Copy with ticked values blacked out (PDF)</button><button type="button" class="btn secondary" data-black-out-copy="html">HTML</button>' +
        '<button type="button" class="btn secondary" data-black-out-copy="json">JSON</button><button type="button" class="btn secondary" data-black-out-copy="zip">Offline bundle (ZIP)</button><label><input type="checkbox" id="crBlackOutAll"> Black out all</label></div>' +
        '<p>Only the copy changes. The case, its evidence files and their SHA-256 stay as they are, and the copy says what kind of value was removed and how often. The ZIP leaves evidence files out, because they can hold the same values. A release below uses the same ticks.</p>' : '') +
      '<small>' + esc(check.note || '') + '</small></div>';
  }

  // S1.14: which findings are ticked in the preview.
  function ticked(body) {
    if (body.querySelector('#crBlackOutAll')?.checked) return {black_out_all: true};
    const ids = [...body.querySelectorAll('[data-black-out]')].filter(x => x.checked).map(x => x.dataset.blackOut);
    return ids.length ? {black_out: ids} : {};
  }

  document.addEventListener('DOMContentLoaded', () => {
    const original = openCase;
    openCase = async function (id) { if ($('crPreviewPanel')) { $('crPreviewPanel').classList.add('hidden'); $('crPreviewBtn').setAttribute('aria-expanded', 'false'); $('crPreviewBody').textContent = ''; } openCaseResetBundle(); await original(id); if (selectedCaseId) await loadExtras(selectedCaseId); };
    $('clKind').addEventListener('change', () => { $('clNet').disabled = $('clKind').value === 'investigation'; });
    $('clForm').addEventListener('submit', ev => { ev.preventDefault(); act(() => api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/links`, {method: 'POST',
      body: JSON.stringify({kind: $('clKind').value, network: $('clKind').value === 'investigation' ? '' : $('clNet').value, reference: $('clRef').value.trim(), note: $('clNote').value})}),
      'Linked to the case').then(() => { $('clRef').value = ''; $('clNote').value = ''; }); });
    $('clTable').addEventListener('click', ev => { const b = ev.target.closest('[data-clrm]'); if (b) act(() => api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/links/${b.dataset.clrm}`, {method: 'DELETE'})); });
    $('cfForm').addEventListener('submit', ev => { ev.preventDefault(); act(() => api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/findings`, {method: 'POST',
      body: JSON.stringify({kind: $('cfKind').value, body: $('cfBody').value})}), 'Finding added').then(() => { $('cfBody').value = ''; }); });
    $('cdForm').addEventListener('submit', ev => { ev.preventDefault(); act(() => api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/decision`, {method: 'POST',
      body: JSON.stringify({decision: $('cdDecision').value, rationale: $('cdRationale').value})}), 'Decision recorded'); });
    const reportActions = $('crPdf').parentElement;
    const reportHeader = reportActions.closest('.sectionhead');
    const previewButton = document.createElement('button');
    previewButton.type = 'button'; previewButton.className = 'btn secondary'; previewButton.id = 'crPreviewBtn';
    previewButton.textContent = 'Preview report evidence'; previewButton.setAttribute('aria-expanded', 'false');
    reportActions.insertBefore(previewButton, $('crPdf'));
    const previewPanel = document.createElement('section');
    previewPanel.id = 'crPreviewPanel'; previewPanel.className = 'card mt hidden';
    previewPanel.setAttribute('aria-labelledby', 'crPreviewTitle');
    previewPanel.innerHTML = '<div class="sectionhead"><div><h3 id="crPreviewTitle">Case report preview</h3><small>Stored case evidence and provenance</small></div><button type="button" class="btn secondary" id="crPreviewClose">Close preview</button></div><div id="crPreviewBody" aria-live="polite"></div>';
    if (reportHeader) reportHeader.after(previewPanel);
    previewButton.addEventListener('click', async () => {
      if (!previewPanel.classList.contains('hidden')) { previewPanel.classList.add('hidden'); previewButton.setAttribute('aria-expanded', 'false'); return; }
      const caseId = selectedCaseId;
      if (!caseId) { notify('Open a case before previewing its report', 'error'); return; }
      previewPanel.classList.remove('hidden'); previewButton.setAttribute('aria-expanded', 'true');
      const body = $('crPreviewBody'); body.textContent = 'Loading report evidence…'; previewButton.disabled = true;
      try {
        const report = await api('/api/v1/cases/' + encodeURIComponent(caseId) + (globalThis.releasesUi?.required() ? '/report/preview' : '/report?format=json'));
        if (selectedCaseId !== caseId) return;
        let revisions = {revisions: []};
        try { revisions = await api('/api/v1/cases/' + encodeURIComponent(caseId) + '/report/revisions'); }
        catch (err) { revisions = {revisions: [], note: 'Released revisions unavailable: ' + (err && err.message ? err.message : 'request failed')}; }
        if (selectedCaseId !== caseId) return;
        body.innerHTML = renderReportPreview(report) + renderReleaseForm(report, (revisions.revisions || []).length);
        $('crRevisions').innerHTML = renderRevisions(revisions);
        body.querySelectorAll('[data-black-out-copy]').forEach(b => b.addEventListener('click', async () => {
          const ticks = ticked(body), format = b.dataset.blackOutCopy;
          if (!Object.keys(ticks).length) { notify('Tick at least one value to black out', 'error'); return; }
          b.disabled = true;
          try { const zip = format === 'zip'; await downloadPost('/api/v1/cases/' + encodeURIComponent(caseId) + (zip ? '/bundle/redacted' : '/report/redacted'), {content_sha256: report.content_sha256, ...(zip ? {} : {format}), ...ticks}, (zip ? 'case-bundle-' : 'case-report-') + caseId + '-blacked-out.' + format); notify('Copy made. Read it before you share it.', 'success'); }
          catch (err) { notify(err.message, 'error'); }
          finally { b.disabled = false; }
        }));
        $('crReleaseBtn').addEventListener('click', async () => {
          const btn = $('crReleaseBtn'); btn.disabled = true;
          try {
            const summary = $('crReleaseSummary').value.trim();
            const headers = await downloadPost('/api/v1/cases/' + encodeURIComponent(caseId) + '/report/release',
              {content_sha256: report.content_sha256, ...ticked(body), ...(summary ? {change_summary: summary} : {})}, 'case-report-' + caseId + '-released.pdf');
            notify('Released ' + (headers.get('X-AMLPro-Report-Revision') || 'revision') + '. Preview again before the next release.', 'success');
            $('crRevisions').innerHTML = renderRevisions(await api('/api/v1/cases/' + encodeURIComponent(caseId) + '/report/revisions'));
          } catch (err) { notify(err.message, 'error'); btn.disabled = false; }
        });
      } catch (err) {
        body.textContent = 'Report preview unavailable: ' + (err && err.message ? err.message : 'request failed');
      } finally { previewButton.disabled = false; }
    });
    $('crPreviewClose').addEventListener('click', () => { previewPanel.classList.add('hidden'); previewButton.setAttribute('aria-expanded', 'false'); });
    $('crPdf').addEventListener('click', () => downloadGet(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/report?format=pdf`, `case-report-${selectedCaseId}.pdf`).catch(err => notify(err.message, 'error')));
    // S8.18: jurisdiction notes on the STR facts draft (drafts only; AMLPro never files).
    const jur = document.createElement('select');
    jur.id = 'crStrJur'; jur.className = 'field'; jur.setAttribute('aria-label', 'Jurisdiction notes for the STR facts draft');
    jur.innerHTML = '<option value="generic">No jurisdiction notes</option><option value="in">India (FIU-IND)</option><option value="us">United States (FinCEN)</option><option value="uk">United Kingdom (NCA)</option><option value="eu">EU member state FIU</option>';
    $('crStr').insertAdjacentElement('afterend', jur);
    $('crStr').addEventListener('click', () => downloadGet(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/report?format=str-facts&jurisdiction=${encodeURIComponent(jur.value)}`, `str-facts-${selectedCaseId}-${jur.value}.md`).catch(err => notify(err.message, 'error')));
    $('crJson').addEventListener('click', () => downloadGet(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/report?format=json`, `case-report-${selectedCaseId}.json`).catch(err => notify(err.message, 'error')));
    const page = document.createElement('button');  // S8.9.01: the same report as one searchable file
    page.type = 'button'; page.className = 'btn secondary'; page.id = 'crHtml'; page.textContent = 'Interactive report (HTML)';
    $('crJson').insertAdjacentElement('afterend', page);
    page.addEventListener('click', () => downloadGet(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/report?format=html`, `case-report-${selectedCaseId}.html`).catch(err => notify(err.message, 'error')));
    // S8.16.01: one ZIP of the case that can be checked without AMLPro. Evidence files only when ticked.
    const bundle = document.createElement('button');
    bundle.type = 'button'; bundle.className = 'btn secondary'; bundle.id = 'crBundle'; bundle.textContent = 'Offline bundle (ZIP)';
    const withFiles = document.createElement('label');
    withFiles.className = 'hint';
    withFiles.innerHTML = '<input type="checkbox" id="crBundleFiles"> Put evidence files in the ZIP (they can hold personal data)';
    reportActions.append(bundle, withFiles);
    openCaseResetBundle = () => { $('crBundleFiles').checked = false; };
    bundle.addEventListener('click', async () => {
      const caseId = selectedCaseId;
      if (!caseId) { notify('Open a case first', 'error'); return; }
      bundle.disabled = true;
      try { await downloadGet(`/api/v1/cases/${encodeURIComponent(caseId)}/bundle?files=${$('crBundleFiles').checked}`, `case-bundle-${caseId}.zip`); }
      catch (err) { notify(err.message, 'error'); }
      finally { bundle.disabled = false; }
    });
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
