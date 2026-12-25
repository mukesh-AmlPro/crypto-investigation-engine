// AMLPro S7.10: authenticated analyst dispositions for visible screening subjects.
'use strict';
(function () {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);
  const validDecision = value => ['confirm', 'reject', 'escalate'].includes(value);
  const hasText = value => typeof value === 'string' && value.trim().length > 0;

  function buildPayload(subject, form) {
    if (!subject || !hasText(subject.network) || !['address', 'transaction', 'alert'].includes(subject.subject_type) ||
        !hasText(subject.subject_id) || !validDecision(form && form.decision) ||
        !hasText(form && form.rationale)) {
      throw new Error('Network, subject, decision, and rationale are required.');
    }
    if (form.rationale.trim().length > 2000) {
      throw new Error('Rationale must be 2,000 characters or fewer.');
    }
    const payload = {
      network: subject.network,
      subject_type: subject.subject_type,
      subject_id: subject.subject_id,
      decision: form.decision,
      rationale: form.rationale.trim()
    };
    const caseId = (form.case_id || subject.case_id || '').trim();
    if (caseId) payload.case_id = caseId;
    return payload;
  }

  function historyUrl(subject) {
    const params = new URLSearchParams({
      network: subject.network,
      subject_type: subject.subject_type,
      subject_id: subject.subject_id,
      limit: '100'
    });
    return '/api/v1/intel/screen/dispositions?' + params.toString();
  }

  function renderHistory(items) {
    if (!Array.isArray(items) || items.some(item => !item || typeof item !== 'object' || Array.isArray(item))) return '<p class="message error">Disposition history is unavailable because the API returned an invalid response.</p>';
    if (!items.length) return '<p class="hint">No analyst dispositions were returned.</p>';
    return '<div class="tablewrap"><table><thead><tr><th>Recorded</th><th>Decision</th><th>Rationale</th><th>Analyst</th><th>Case</th></tr></thead><tbody>' +
      items.map(item => '<tr><td>' + esc(item.created_at || 'Time unavailable') + '</td><td>' +
        esc(item.decision || 'Decision unavailable') + '</td><td>' + esc(item.rationale || 'Rationale unavailable') +
        '</td><td>' + esc(item.analyst_email || item.analyst_user_id || 'Analyst unavailable') + '</td><td>' +
        esc(item.case_id || '—') + '</td></tr>').join('') + '</tbody></table></div>';
  }

  function formMarkup(subject, fixedCase) {
    const caseControl = fixedCase
      ? '<p class="hint">Linked case: <b>' + esc(fixedCase) + '</b></p>'
      : '<label class="formrow hint">Optional authorized case ID <input class="field" name="case_id" maxlength="80" autocomplete="off"></label>';
    return '<section data-disposition-panel class="message mt" aria-label="Analyst disposition">' +
      '<b>Record an analyst disposition</b>' +
      '<p class="hint">This is an append-only, subject-level review record. It does not alter sanctions facts, labels, alerts, or risk calculations and is not a snapshot of a screening result.</p>' +
      '<form data-disposition-form class="grid" style="gap:8px">' +
      '<label class="hint">Decision <select class="field" name="decision" required>' +
      '<option value="">Select…</option><option value="confirm">Confirm</option><option value="reject">Reject</option><option value="escalate">Escalate</option></select></label>' +
      '<label class="hint">Rationale (required) <textarea class="field" name="rationale" maxlength="2000" required></textarea></label>' +
      caseControl +
      '<div class="formrow"><button class="btn secondary" type="submit">Save disposition</button>' +
      '<button class="btn secondary" type="button" data-disposition-history>View history</button></div>' +
      '<div data-disposition-status aria-live="polite"></div></form>' +
      '<div data-disposition-history-results></div></section>';
  }

  function mount(host, subject, fixedCase) {
    if (!host || host.querySelector('[data-disposition-panel]')) return null;
    host.insertAdjacentHTML('beforeend', formMarkup(subject, fixedCase));
    const panel = host.querySelector('[data-disposition-panel]');
    const form = panel && panel.querySelector('[data-disposition-form]');
    const status = panel && panel.querySelector('[data-disposition-status]');
    const history = panel && panel.querySelector('[data-disposition-history-results]');
    if (!form) return panel;

    const setStatus = (message, error) => {
      status.innerHTML = message ? '<p class="' + (error ? 'message error' : 'hint') + '">' + esc(message) + '</p>' : '';
    };
    let historyVersion = 0;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const submit = form.querySelector('[type="submit"]');
      if (submit.disabled) return;
      submit.disabled = true;
      setStatus('Saving audited disposition…', false);
      try {
        const payload = buildPayload(subject, {
          decision: form.elements.namedItem('decision').value,
          rationale: form.elements.namedItem('rationale').value,
          case_id: fixedCase || (form.elements.namedItem('case_id') && form.elements.namedItem('case_id').value)
        });
        await api('/api/v1/intel/screen/dispositions', {method: 'POST', body: JSON.stringify(payload)});
        setStatus('Disposition recorded. Screening and risk results were not changed.', false);
        historyVersion++;
        historyButton.disabled = false;
        history.innerHTML = '<p class="hint">Reload history to see the recorded disposition.</p>';
        form.reset();
        globalThis.screeningQueue?.refresh();
      } catch (error) {
        setStatus(error.message || 'Could not save disposition.', true);
      } finally {
        submit.disabled = false;
      }
    });
    const historyButton = form.querySelector('[data-disposition-history]');
    historyButton.addEventListener('click', async () => {
      const version = ++historyVersion;
      historyButton.disabled = true;
      history.innerHTML = globalThis.loadingHtml?.('the decisions', 2) ?? '<p class=\"hint\">Loading…</p>';
      try {
        const result = await api(historyUrl(subject));
        if (version !== historyVersion) return;
        history.innerHTML = '<h4>Analyst disposition history</h4>' + renderHistory(result && result.items);
      } catch (error) {
        if (version !== historyVersion) return;
        history.innerHTML = '<p class="message error">' + esc(error.message || 'Could not load disposition history.') + '</p>';
      } finally {
        if (version === historyVersion) historyButton.disabled = false;
      }
    });
    return panel;
  }

  function attachAddressPanels(container, context) {
    if (!container || !context || !context.addresses || !context.addresses.length) return;
    const allowed = new Set(context.addresses);
    container.querySelectorAll('details.ind').forEach(details => {
      if (details.querySelector('[data-disposition-panel]')) return;
      const address = details.querySelector('summary a')?.textContent?.trim();
      if (!address || !allowed.has(address)) return;
      mount(details, {network: context.network, subject_type: 'address', subject_id: address});
    });
  }

  function attachTransactionPanel(container, context) {
    if (!container || !context || !context.network || !context.txHash ||
        container.querySelector('[data-disposition-panel]') ||
        container.querySelector('.message.error') ||
        !container.textContent.includes('participants screened')) return;
    mount(container, {network: context.network, subject_type: 'transaction', subject_id: context.txHash});
  }

  async function attachAlert(button) {
    if (!button || button.dataset.dispositionLoaded) return;
    button.dataset.dispositionLoaded = 'true';
    button.disabled = true;
    try {
      const alert = await api('/api/v1/monitoring/alerts/' + encodeURIComponent(button.dataset.dispositionAlert));
      const actions = button.closest('.formrow');
      if (!actions || !alert || !hasText(alert.id) || !hasText(alert.network)) {
        button.insertAdjacentHTML('afterend', '<span class="hint">Alert subject details unavailable.</span>');
        return;
      }
      const host = document.createElement('div');
      host.className = 'mt';
      button.closest('td').appendChild(host);
      mount(host, {network: alert.network, subject_type: 'alert', subject_id: alert.id, case_id: alert.case_id || ''}, alert.case_id || '');
    } catch (error) {
      delete button.dataset.dispositionLoaded;
      button.insertAdjacentHTML('afterend', '<span class="message error">' + esc(error.message || 'Could not load this alert.') + '</span>');
    } finally {
      button.disabled = false;
    }
  }

  function install() {
    const addressForm = document.getElementById('scForm');
    const addressResult = document.getElementById('scResult');
    const txForm = document.getElementById('scTxForm');
    const txResult = document.getElementById('scTxResult');
    const alertTable = document.getElementById('alTable');
    let addressContext = null, transactionContext = null;

    if (addressForm && addressResult) {
      addressForm.addEventListener('submit', () => {
        const raw = document.getElementById('scAddrs')?.value || '';
        addressContext = {
          network: document.getElementById('scNet')?.value || '',
          addresses: raw.split(/[\s,;]+/).map(value => value.trim()).filter(Boolean)
        };
      }, true);
      new MutationObserver(() => attachAddressPanels(addressResult, addressContext))
        .observe(addressResult, {childList: true, subtree: true});
    }
    if (txForm && txResult) {
      txForm.addEventListener('submit', () => {
        transactionContext = {
          network: document.getElementById('scTxNet')?.value || '',
          txHash: document.getElementById('scTxHash')?.value?.trim() || ''
        };
      }, true);
      new MutationObserver(() => attachTransactionPanel(txResult, transactionContext))
        .observe(txResult, {childList: true, subtree: true});
    }
    if (alertTable) {
      const addAlertActions = () => alertTable.querySelectorAll('[data-al][data-act]').forEach(action => {
        if (action.dataset.act !== 'comments' || action.dataset.dispositionButton) return;
        const id = action.dataset.al;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn secondary';
        button.textContent = 'Record disposition';
        button.dataset.dispositionAlert = id;
        action.dataset.dispositionButton = 'true';
        action.closest('.formrow')?.appendChild(button);
      });
      alertTable.addEventListener('click', event => {
        const button = event.target.closest('[data-disposition-alert]');
        if (button) attachAlert(button);
      });
      new MutationObserver(addAlertActions).observe(alertTable, {childList: true, subtree: true});
      addAlertActions();
    }
  }

  const publicApi = {buildPayload, historyUrl, renderHistory, formMarkup, mount, install};
  globalThis.screeningDispositions = publicApi;
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, {once: true});
    else install();
  }
}());
