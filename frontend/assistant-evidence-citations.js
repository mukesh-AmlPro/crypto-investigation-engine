// AMLPro: display wallet-assistant evidence IDs against the returned evidence register.
'use strict';
(function () {
  const e = value => escapeHtml(String(value ?? ''));

  function renderState(state) {
    if (state === 'loading') return '<p class="hint">Loading wallet explanation evidence…</p>';
    if (state === 'error') return '<div class="message error">The wallet profile request failed; evidence-linked explanation is unavailable. See the profile error above.</div>';
    return '<div class="message error">Wallet explanation evidence is unavailable.</div>';
  }

  function renderEvidenceExplanation(assistant) {
    if (!assistant || typeof assistant !== 'object' || Array.isArray(assistant)) {
      return '<section aria-label="Wallet explanation evidence"><h3 style="font-size:14px">Wallet explanation evidence</h3>' +
        '<p class="hint">The profile did not return an assistant object; evidence-linked explanations are unavailable.</p></section>';
    }

    const hasFindings = Object.prototype.hasOwnProperty.call(assistant, 'findings');
    const hasRegister = Object.prototype.hasOwnProperty.call(assistant, 'evidence');
    const findings = Array.isArray(assistant.findings) ? assistant.findings : null;
    const evidence = Array.isArray(assistant.evidence) ? assistant.evidence : null;
    const warnings = [];
    const register = new Map();

    if (!hasFindings) warnings.push('The API response did not include findings; wallet explanation capability is unavailable.');
    else if (!findings) warnings.push('The API returned findings in an unsupported shape.');
    if (!hasRegister) warnings.push('The API response did not include the evidence register.');
    else if (!evidence) warnings.push('The API returned the evidence register in an unsupported shape.');
    if (evidence) {
      for (const record of evidence) {
        if (!record || typeof record !== 'object' || typeof record.id !== 'string' || !record.id.trim()) {
          warnings.push('An evidence record was omitted because its stable ID was unavailable.');
          continue;
        }
        if (register.has(record.id)) {
          if (register.get(record.id)) warnings.push('Duplicate evidence ID omitted: ' + record.id);
          register.set(record.id, null);
        } else {
          register.set(record.id, record);
        }
      }
    }

    const findingHtml = [];
    if (findings && findings.length === 0) {
      findingHtml.push('<p class="hint">No supported wallet-assistant findings were returned; this is not a no-risk result.</p>');
    } else if (findings) {
      for (const finding of findings) {
        if (!finding || typeof finding !== 'object') {
          warnings.push('A finding was omitted because the API returned an invalid record.');
          continue;
        }
        const title = typeof finding.title === 'string' ? finding.title : 'Finding title unavailable';
        if (!Array.isArray(finding.evidence_ids)) {
          findingHtml.push('<article><b>' + e(title) + '</b><p class="hint">Evidence IDs were not returned for this finding.</p></article>');
          continue;
        }
        const ids = [...new Set(finding.evidence_ids.filter(id => typeof id === 'string' && id.trim()))];
        const records = ids.map(id => [id, register.get(id)]);
        const linked = records.filter(([, record]) => record);
        const missing = records.filter(([, record]) => record === undefined).map(([id]) => id);
        const rows = linked.map(([id, record]) =>
          '<tr><td><b>' + e(id) + '</b></td><td>' + e(record.network || 'unavailable') + '</td>' +
          '<td class="mono">' + e(record.tx_hash || 'unavailable') + '</td><td>' + e(record.block ?? 'unavailable') + '</td>' +
          '<td>' + e(record.timestamp || 'unavailable') + '</td><td>' + e(record.source || 'unavailable') + '</td>' +
          '<td>' + e(record.retrieved_at || 'unavailable') + '</td></tr>').join('');
        findingHtml.push('<article><b>' + e(title) + '</b>' +
          (ids.length ? '<p class="hint">Returned evidence IDs: ' + ids.map(e).join(', ') + '</p>' :
            '<p class="hint">No evidence IDs were returned for this finding.</p>') +
          (rows ? '<div class="tablewrap"><table><thead><tr><th>Evidence ID</th><th>Network</th><th>Transaction</th><th>Block</th><th>Observed time</th><th>Source</th><th>Retrieved</th></tr></thead><tbody>' + rows + '</tbody></table></div>' : '') +
          (missing.length ? '<p class="message error">Evidence register record(s) not returned for ID(s): ' + missing.map(e).join(', ') + '.</p>' : '') +
          '</article>');
      }
    }

    return '<section aria-label="Wallet explanation evidence"><h3 style="font-size:14px">Wallet explanation evidence</h3>' +
      warnings.map(warning => '<p class="message error">' + e(warning) + '</p>').join('') +
      (findingHtml.length ? findingHtml.join('') : findings && findings.length ? '<p class="hint">No valid finding records were returned.</p>' : '') +
      '<p class="hint">This view maps wallet-profile findings to the evidence records returned by the API. It does not generate explanations for standalone transactions or selected graph paths because those APIs do not return an evidence-linked explanation payload.</p></section>';
  }

  function install() {
    const target = document.getElementById('wAssistant');
    if (!target) return;
    const anchor = document.getElementById('wAssistantEvidenceGaps') || target;
    anchor.insertAdjacentHTML('afterend',
      '<details class="mt"><summary class="hint">Evidence records behind each lead</summary>' +
      '<div id="wAssistantEvidenceCitations" class="hint mt" aria-live="polite">' + renderState('loading') + '</div></details>');
    const panel = document.getElementById('wAssistantEvidenceCitations');
    if (!panel) return;

    const refresh = () => {
      let profile = null;
      try {
        profile = typeof W !== 'undefined' && W && W.profile ? W.profile : null;
      } catch (_) { profile = null; }
      panel.innerHTML = profile ? renderEvidenceExplanation(profile.assistant) : renderState('loading');
    };
    const message = document.getElementById('walletMessage');
    if (typeof MutationObserver === 'function') {
      new MutationObserver(refresh).observe(target, {childList: true, subtree: true});
      if (message) new MutationObserver(() => {
        const text = String(message.textContent || '');
        // A hidden message keeps its last text ("Retrieving …"), so hidden is checked first.
        if (message.classList && message.classList.contains('hidden')) refresh();
        else if (message.classList && message.classList.contains('error')) panel.innerHTML = renderState('error');
        else if (/^Retrieving /.test(text)) panel.innerHTML = renderState('loading');
      }).observe(message, {childList: true, characterData: true, subtree: true, attributes: true});
    }
    refresh();
  }

  globalThis.assistantEvidenceCitations = {renderEvidenceExplanation, renderState, install};
  if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', install, {once: true});
})();
