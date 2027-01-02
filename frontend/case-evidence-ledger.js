// AMLPro S8.6: show returned evidence provenance and integrity fields in the case workspace.
'use strict';
(function () {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);
  const display = value => value === null || value === undefined || value === ''
    ? 'Unavailable (not returned)' : String(value);

  function safeSourceUrl(value) {
    if (typeof value !== 'string' || !value.trim()) return '';
    try {
      const url = new URL(value);
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password ||
          url.search || url.hash) return '';
      return url.href;
    } catch (_) {
      return '';
    }
  }

  function fileForEvidence(evidence, files) {
    if (!evidence || !Array.isArray(files) || !evidence.id) return null;
    return files.find(file => file && file.evidence_id === evidence.id) || null;
  }

  function rawEvidenceCell(evidence, file) {
    if (file) {
      const snapshot = evidence.evidence_type === 'investigation_snapshot';
      const state = file.available === false ? 'Vault file unavailable' : 'Encrypted file in the evidence vault';
      const action = file.available === false ? '' :
        '<div class="formrow mt"><button class="btn secondary" type="button" data-ledger-action="download" data-file-id="' +
        esc(file.id) + '">Download raw file</button>' +
        (evidence.can_verify === false ? '' : '<button class="btn secondary" type="button" data-ledger-action="verify" data-file-id="' +
          esc(file.id) + '">Verify integrity</button>') + '</div>';
      return '<p>' + (snapshot ? 'Investigation snapshot: ' : '') + esc(state) +
        ' · ' + esc(file.original_filename || 'Filename unavailable') + '</p>' +
        '<p class="hint">SHA-256: ' + esc(file.sha256 || 'Unavailable (not returned)') +
        ' · size: ' + esc(file.size_bytes ?? 'Unavailable (not returned)') +
        ' bytes · file integrity status: ' + esc(evidence.verification_status || 'Unavailable (not returned)') +
        ' · last verification: ' + esc(file.last_verification_result || 'Not verified / not returned') +
        (file.last_verified_at ? ' at ' + esc(file.last_verified_at) : '') + '</p>' + action;
    }
    if (evidence.evidence_type === 'investigation_snapshot') {
      return '<p class="hint">No matching encrypted vault file was returned for this snapshot evidence ID.</p>';
    }
    return '<details><summary>Stored reference / snapshot pointer</summary><pre class="message" style="white-space:pre-wrap;overflow-wrap:anywhere">' +
      esc(evidence.reference || 'No reference returned') +
      (evidence.description ? '\n\n' + esc(evidence.description) : '') + '</pre></details>' +
      '<p class="hint">No raw-file digest was returned for this reference.</p>';
  }

  function renderLedger(caseData) {
    const record = caseData && typeof caseData === 'object' && !Array.isArray(caseData) ? caseData : {};
    const items = Array.isArray(record.evidence) ? record.evidence : [];
    const files = Array.isArray(record.evidence_files) ? record.evidence_files : [];
    if (!items.length) {
      return '<p class="empty">No evidence ledger records were returned for this case.</p>';
    }
    const rows = items.map(item => {
      if (!item || typeof item !== 'object') {
        return '<tr><td colspan="7" class="message error">An invalid evidence record was omitted.</td></tr>';
      }
      const file = fileForEvidence(item, files);
      const findings = Array.isArray(item.linked_findings) && item.linked_findings.length
        ? item.linked_findings.map(id => '<span class="tag">' + esc(id) + '</span>').join(' ')
        : 'None returned';
      const sourceUrl = safeSourceUrl(item.source_url);
      const source = esc(item.source || 'Source unavailable') +
        (sourceUrl ? ' · <a class="link" href="' + esc(sourceUrl) +
          '" target="_blank" rel="noopener noreferrer">Open source</a>' : '');
      const times = [
        '<b>Captured (source-reported):</b> ' + esc(display(item.captured_at)),
        '<b>Retrieved by AMLPro:</b> ' + esc(display(item.retrieved_at)),
        '<b>Published (source-reported):</b> ' + esc(display(item.published_at)),
        '<b>Added to case:</b> ' + esc(display(item.created_at))
      ].join('<br>');
      const analyst = item.created_by || 'Analyst unavailable';
      const limitations = item.limitations || 'No limitations returned';
      return '<tr><td class="mono">' + esc(item.id || 'ID unavailable') + '</td>' +
        '<td>' + esc(item.evidence_type || 'Type unavailable') + '</td>' +
        '<td><b>' + esc(item.label || 'Label unavailable') + '</b><br>' + source + '</td>' +
        '<td>' + times + '</td><td>' + rawEvidenceCell({...item, can_verify: record.can_edit === true}, file) + '</td>' +
        '<td>' + esc(analyst) + '<br><b>Verification status:</b> ' + esc(item.verification_status || 'Unverified / not returned') +
        '<br><b>Limitations:</b> ' + esc(limitations) + '</td><td>' + findings + '</td></tr>';
    }).join('');
    return '<p class="notice">Source capture and publication times are analyst-entered source reports. AMLPro retrieval time is server-recorded. Vault verification checks stored-file integrity only; it does not prove source authenticity, attribution, or the truth of a statement.</p>' +
      '<div class="tablewrap"><table><thead><tr><th>Evidence ID</th><th>Type</th><th>Label / source</th><th>Provenance times</th><th>Raw reference / vault file and hash</th><th>Analyst / verification / limitations</th><th>Linked findings</th></tr></thead><tbody>' +
      rows + '</tbody></table></div>';
  }

  // Transactions in the evidence, asked again on the chain when the investigator wants it (S2.10).
  const TX = /^(0x)?[0-9a-f]{64}$|^[1-9A-HJ-NP-Za-km-z]{80,90}$/i;
  function offerChainCheck(panel, data, caseId) {
    const network = data.case?.network || data.network, rows = (data.evidence || []).filter(i => i && TX.test(String(i.reference || '').trim()));
    if (!network || !rows.length || !globalThis.chainCheck) return;
    panel.insertAdjacentHTML('beforeend', '<p><button type="button" class="btn secondary" data-chain-check>Are these transactions still on the chain?</button> <span class="hint">Asks the network\'s source for ' + rows.length + ' transaction(s). Uses no search.</span></p><div data-chain-out aria-live="polite"></div>');
    const button = panel.querySelector('[data-chain-check]'), out = panel.querySelector('[data-chain-out]');
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        const found = await globalThis.chainCheck.check(rows.map(i => ({network, tx_hash: String(i.reference).trim()})), network, true);
        if (typeof selectedCaseId !== 'undefined' && selectedCaseId !== caseId) return;
        out.innerHTML = '<div class="tablewrap"><table><thead><tr><th>Transaction</th><th>Now</th><th>Detail</th></tr></thead><tbody>' + [...found.results.values()].map(r => '<tr><td class="mono">' + esc(r.tx_hash) + '</td><td>' +
          esc(globalThis.chainCheck.WORD[r.state] || r.state) + (r.block != null ? ', block ' + esc(r.block) : '') + '</td><td>' + esc(r.detail) + '</td></tr>').join('') + '</tbody></table></div>' + (found.left ? '<p class="hint">' + found.left + ' more were not asked.</p>' : '');
      } catch (err) { out.innerHTML = '<div class="message error">' + esc(err.message) + '</div>'; } finally { button.disabled = false; }
    });
  }

  async function load(caseId) {
    const panel = document.getElementById('caseEvidenceLedger');
    if (!panel || !caseId) return;
    panel.innerHTML = '<p class="hint" role="status">Loading evidence provenance…</p>';
    try {
      const data = await api('/api/v1/cases/' + encodeURIComponent(caseId));
      if (typeof selectedCaseId !== 'undefined' && selectedCaseId !== caseId) return;
      panel.innerHTML = renderLedger(data);
      offerChainCheck(panel, data, caseId);
    } catch (_) {
      if (typeof selectedCaseId !== 'undefined' && selectedCaseId !== caseId) return;
      panel.innerHTML = '<div class="message error">Evidence provenance could not be loaded. Existing case evidence and vault controls remain available above.</div>';
    }
  }

  function install() {
    const anchor = document.getElementById('caseEvidence');
    if (!anchor || !anchor.insertAdjacentHTML || typeof openCase !== 'function') return;
    anchor.insertAdjacentHTML('afterend',
      '<section id="caseEvidenceLedger" class="card mt" aria-live="polite"><div class="sectionhead"><h3>Evidence provenance ledger</h3></div><p class="hint">Additional source and integrity metadata returned by the case API.</p></section>');
    const panel = document.getElementById('caseEvidenceLedger');
    panel.addEventListener('click', event => {
      const button = event.target.closest('[data-ledger-action]');
      if (!button) return;
      const id = button.dataset.fileId;
      const selector = button.dataset.ledgerAction === 'download' ? '[data-dl]' : '[data-verify]';
      const target = Array.from(document.querySelectorAll('#evidenceFiles ' + selector))
        .find(control => control.dataset[button.dataset.ledgerAction === 'download' ? 'dl' : 'verify'] === id);
      if (target && !target.disabled) target.click();
    });
    const original = openCase;
    openCase = async function (id) {
      await original(id);
      const activeId = typeof selectedCaseId === 'undefined' ? id : selectedCaseId;
      if (activeId) await load(activeId);
    };
    globalThis.caseEvidenceLedger = {renderLedger, safeSourceUrl, load};
  }

  globalThis.caseEvidenceLedger = {renderLedger, safeSourceUrl, load};
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, {once: true});
    else install();
  }
}());
