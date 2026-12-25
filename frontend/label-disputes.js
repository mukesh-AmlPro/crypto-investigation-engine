// S7.13 authenticated label correction intake and human review UI.
// Server authorization, tenant scoping, dispute history, and all state transitions remain authoritative.
'use strict';
(function () {
  const REPORT_TYPES = ['incorrect_attribution', 'outdated', 'wrong_category', 'other'];
  const REVIEW_DECISIONS = ['start_review', 'dismiss', 'correction_required'];
  const APPEAL_REVIEW_DECISIONS = ['reopen_review', 'dismiss'];
  const statusText = (node, text, role) => {
    node.textContent = String(text ?? '');
    if (role) node.setAttribute('role', role);
  };

  function disputeUrl(labelId) {
    return '/api/v1/labels/records/' + encodeURIComponent(String(labelId)) + '/disputes';
  }
  function disputesUrl() {
    return '/api/v1/labels/disputes?limit=100';
  }
  function disputeEventsUrl(disputeId) {
    return '/api/v1/labels/disputes/' + encodeURIComponent(String(disputeId)) + '/events';
  }
  function reviewUrl(disputeId) {
    return '/api/v1/labels/disputes/' + encodeURIComponent(String(disputeId)) + '/review';
  }
  function appealUrl(disputeId) {
    return '/api/v1/labels/disputes/' + encodeURIComponent(String(disputeId)) + '/appeals';
  }
  function appealReviewUrl(disputeId) {
    return appealUrl(disputeId) + '/review';
  }
  function buildDisputePayload(reportType, rationale, evidenceUrl) {
    const reason = typeof rationale === 'string' ? rationale.trim() : '';
    const evidence = typeof evidenceUrl === 'string' ? evidenceUrl.trim() : '';
    if (!REPORT_TYPES.includes(reportType)) throw new Error('Choose a correction report type.');
    if (reason.length < 10 || reason.length > 4000) throw new Error('Provide a specific rationale between 10 and 4,000 characters.');
    if (evidence.length > 500) throw new Error('Evidence URL must be at most 500 characters.');
    if (evidence) {
      let parsed;
      try { parsed = new URL(evidence); } catch (_error) { throw new Error('Evidence URL must be a valid HTTP(S) URL.'); }
      if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.hostname || parsed.username || parsed.password) {
        throw new Error('Evidence URL must be a valid HTTP(S) URL without embedded credentials.');
      }
    }
    return {report_type: reportType, rationale: reason, evidence_url: evidence};
  }
  function buildReviewPayload(decision, rationale) {
    const reason = typeof rationale === 'string' ? rationale.trim() : '';
    if (!REVIEW_DECISIONS.includes(decision)) throw new Error('Choose a supported review decision.');
    if (reason.length < 10 || reason.length > 2000) throw new Error('Provide a review rationale between 10 and 2,000 characters.');
    return {decision, rationale: reason};
  }
  function buildAppealPayload(rationale, evidenceUrl) {
    const reason = typeof rationale === 'string' ? rationale.trim() : '';
    const evidence = typeof evidenceUrl === 'string' ? evidenceUrl.trim() : '';
    if (reason.length < 10 || reason.length > 4000) throw new Error('Provide a specific appeal rationale between 10 and 4,000 characters.');
    if (evidence.length > 500) throw new Error('Evidence URL must be at most 500 characters.');
    if (evidence) {
      let parsed;
      try { parsed = new URL(evidence); } catch (_error) { throw new Error('Evidence URL must be a valid HTTP(S) URL.'); }
      if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.hostname || parsed.username || parsed.password) {
        throw new Error('Evidence URL must be a valid HTTP(S) URL without embedded credentials.');
      }
    }
    return {rationale: reason, evidence_url: evidence};
  }
  function buildAppealReviewPayload(decision, rationale) {
    const reason = typeof rationale === 'string' ? rationale.trim() : '';
    if (!APPEAL_REVIEW_DECISIONS.includes(decision)) throw new Error('Choose a supported appeal decision.');
    if (reason.length < 10 || reason.length > 2000) throw new Error('Provide an appeal review rationale between 10 and 2,000 characters.');
    return {decision, rationale: reason};
  }
  function visibleDisputes(payload) {
    return payload && typeof payload === 'object' && Array.isArray(payload.items)
      ? payload.items.filter(x => x && typeof x === 'object' && !Array.isArray(x)) : null;
  }
  function reviewable(dispute) {
    return !!dispute && ['new', 'in_review'].includes(String(dispute.status || '').toLowerCase());
  }
  function appealable(dispute) {
    return !!dispute && ['dismissed', 'correction_required'].includes(String(dispute.status || '').toLowerCase());
  }

  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = String(text);
    if (className) node.className = className;
    return node;
  }
  function fieldLabel(label, control) {
    const wrap = el('label', undefined, 'hint');
    wrap.append(el('span', label), control);
    return wrap;
  }
  function addWalletForm() {
    const host = document.getElementById('wLabels');
    const profile = typeof W !== 'undefined' && W && W.profile ? W.profile : null;
    if (!host || !profile) return;
    document.getElementById('walletLabelDisputeForm')?.remove();
    const card = el('section', undefined, 'card mt');
    card.id = 'walletLabelDisputeForm';
    card.append(el('h3', 'Report a label concern'));
    card.append(el('p', 'A report requests human review. It does not change the current label, sanctions result, or risk output.', 'hint'));
    const labels = Array.isArray(profile.labels) ? profile.labels.filter(x => x && typeof x.id === 'string' && x.id) : [];
    if (!labels.length) {
      card.append(el('p', 'No reportable label record with a server-provided ID is available for this wallet.', 'empty'));
      host.after(card);
      return;
    }
    const form = el('form', undefined, 'grid');
    form.style.gap = '8px';
    const labelSelect = el('select', undefined, 'field');
    labelSelect.required = true;
    labelSelect.setAttribute('aria-label', 'Label to report');
    labels.forEach(label => {
      const option = el('option', [label.label, label.classification, label.source].filter(Boolean).join(' · '));
      option.value = label.id;
      labelSelect.append(option);
    });
    const typeSelect = el('select', undefined, 'field');
    typeSelect.setAttribute('aria-label', 'Correction report type');
    REPORT_TYPES.forEach(type => typeSelect.append(el('option', type.replaceAll('_', ' '))));
    const rationale = el('textarea', undefined, 'field');
    rationale.required = true; rationale.minLength = 10; rationale.maxLength = 4000; rationale.rows = 3;
    rationale.placeholder = 'Explain the specific attribution, date, category, or other concern.';
    rationale.setAttribute('aria-label', 'Correction rationale');
    const evidence = el('input', undefined, 'field');
    evidence.type = 'url'; evidence.maxLength = 500;
    evidence.placeholder = 'Optional public evidence URL (HTTP or HTTPS)';
    evidence.setAttribute('aria-label', 'Optional evidence URL');
    const submit = el('button', 'Submit for review', 'btn');
    submit.type = 'submit';
    const message = el('div', '', 'message hidden');
    message.setAttribute('role', 'status'); message.setAttribute('aria-live', 'polite');
    form.append(fieldLabel('Label', labelSelect), fieldLabel('Report type', typeSelect),
      fieldLabel('Rationale (10–4,000 characters)', rationale), fieldLabel('Evidence URL (optional)', evidence), submit, message);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      let payload;
      try { payload = buildDisputePayload(typeSelect.value, rationale.value, evidence.value); }
      catch (error) { message.className = 'message error'; statusText(message, error.message, 'alert'); return; }
      submit.disabled = true;
      message.className = 'message'; statusText(message, 'Submitting correction report…', 'status');
      try {
        const result = await api(disputeUrl(labelSelect.value), {method: 'POST', body: JSON.stringify(payload)});
        message.className = 'message success';
        statusText(message, 'Report ' + (result.id || 'recorded') + ' · status ' + (result.status || 'unavailable') +
          '. ' + (result.message || 'The server recorded the report; current label and risk output remain unchanged.'), 'status');
        rationale.value = ''; evidence.value = '';
        await refreshDisputes();
      } catch (error) {
        message.className = 'message error';
        statusText(message, error && error.message ? error.message : 'Correction report could not be submitted.', 'alert');
      } finally { submit.disabled = false; }
    });
    card.append(form);
    host.after(card);
  }

  function renderEvents(container, payload) {
    container.replaceChildren();
    if (!payload || !Array.isArray(payload.events)) {
      statusText(container.appendChild(el('p', 'Audit history is unavailable because the API returned no event list.', 'message error')), 'Audit history is unavailable because the API returned no event list.', 'alert');
      return;
    }
    if (!payload.events.length) {
      container.append(el('p', 'No review events were returned.', 'hint'));
      return;
    }
    const list = el('ol');
    payload.events.forEach(event => {
      const item = el('li', undefined, 'hint');
      item.textContent = [event.created_at, event.action, event.actor_email, event.rationale].filter(Boolean).join(' · ');
      list.append(item);
    });
    container.append(list);
    if (payload.label_changed === false) container.append(el('p', 'This report history does not mean the underlying label changed.', 'hint'));
  }

  function renderDispute(item, isAdmin) {
    const article = el('article', undefined, 'card mt');
    const title = [item.report_type, item.status, item.created_at].filter(Boolean).join(' · ');
    article.append(el('h4', title || 'Correction report'));
    const fields = [
      ['Reporter', isAdmin ? item.reporter_email : 'Your submitted report'],
      ['Network / address', [item.network, item.address].filter(Boolean).join(' · ')],
      ['Label ID', item.label_id],
      ['Rationale', item.rationale],
      ['Evidence URL', item.evidence_url],
      ['Updated', item.updated_at],
      ['Reviewed by', isAdmin ? item.reviewed_by : (item.reviewed_at ? 'Review recorded' : '')],
      ['Review rationale', item.resolution_rationale]
    ];
    fields.forEach(([label, value]) => { if (value) article.append(el('p', label + ': ' + value, 'hint')); });
    if (item.status === 'correction_required') {
      article.append(el('p', 'Correction was requested for follow-up through the existing manual label review process. This UI does not change the label or recalculate risk.', 'notice'));
    } else if (item.status === 'dismissed') {
      article.append(el('p', 'This report was dismissed. The displayed label and risk output were not changed by this decision.', 'hint'));
    }
    const events = el('details', undefined, 'mt');
    events.dataset.disputeEvents = item.id;
    events.append(el('summary', 'Append-only review history', 'hint'));
    const eventContent = el('div', 'Open to load server-recorded submission and review events.', 'hint');
    events.append(eventContent);
    let loaded = false, loading = false;
    events.addEventListener('toggle', async () => {
      if (!events.open || loaded || loading) return;
      loading = true; eventContent.textContent = 'Loading review history…'; eventContent.setAttribute('role', 'status');
      try {
        const history = await api(disputeEventsUrl(item.id));
        renderEvents(eventContent, history);
        loaded = true;
      } catch (_error) {
        eventContent.textContent = 'Review history could not be loaded. Retry by closing and reopening this disclosure.';
        eventContent.setAttribute('role', 'alert');
      } finally { loading = false; }
    });
    article.append(events);
    if (isAdmin) {
      // labelimpact.js loads and shows the list.
      const impact = el('div', undefined, 'mt'), show = el('button', 'Show results that rest on this label', 'btn secondary'), out = el('div');
      show.type = 'button'; show.dataset.labelImpact = String(item.id); out.setAttribute('aria-live', 'polite');
      impact.append(show, out); article.append(impact);
    }
    if (isAdmin && reviewable(item)) article.append(reviewControls(item, async () => refreshDisputes()));
    if (appealable(item)) article.append(appealPanel(item, isAdmin, async () => refreshDisputes()));
    return article;
  }

  function appealPanel(dispute, isAdmin, onChanged) {
    const details = el('details', undefined, 'mt');
    details.dataset.disputeAppeal = dispute.id;
    details.append(el('summary', isAdmin ? 'Appeal review' : 'Appeal this decision', 'btn secondary'));
    const content = el('div', 'Open to check whether an appeal was filed.', 'hint');
    details.append(content);
    let loaded = false, loading = false;
    details.addEventListener('toggle', async () => {
      if (!details.open || loaded || loading) return;
      loading = true;
      content.replaceChildren(el('p', 'Loading appeal record…', 'hint'));
      try {
        const state = await api(appealUrl(dispute.id));
        content.replaceChildren();
        if (!state || typeof state !== 'object') throw new Error('Appeal response is unavailable.');
        if (!state.appeal) {
          content.append(el('p', isAdmin ? 'No appeal has been submitted.' : 'No appeal has been submitted for this decision.', 'hint'));
          if (!isAdmin) content.append(appealSubmissionForm(dispute, onChanged));
        } else {
          content.append(el('p', 'Appeal status: ' + String(state.status || 'unavailable'), 'hint'));
          content.append(el('p', 'Rationale: ' + String(state.appeal.rationale || ''), 'hint'));
          if (state.appeal.evidence_url) content.append(el('p', 'Evidence URL: ' + String(state.appeal.evidence_url), 'hint'));
          if (Array.isArray(state.events) && state.events.length) {
            const list = el('ol');
            state.events.forEach(event => list.append(el('li', [event.created_at, event.action, event.actor_email, event.rationale].filter(Boolean).join(' · '), 'hint')));
            content.append(list);
          }
          if (isAdmin && state.status === 'pending_review') content.append(appealReviewForm(dispute, onChanged));
          content.append(el('p', 'Appeal actions record human review only; labels and risk output are unchanged.', 'hint'));
        }
        loaded = true;
      } catch (error) {
        content.replaceChildren(el('p', error && error.message ? error.message : 'Appeal status could not be loaded. Reopen this panel to retry.', 'message error'));
      } finally { loading = false; }
    });
    return details;
  }

  function appealSubmissionForm(dispute, onChanged) {
    const form = el('form', undefined, 'grid'); form.style.gap = '8px';
    const rationale = el('textarea', undefined, 'field');
    rationale.required = true; rationale.minLength = 10; rationale.maxLength = 4000; rationale.rows = 3;
    rationale.placeholder = 'Explain why the resolved correction decision should be reviewed again.';
    rationale.setAttribute('aria-label', 'Appeal rationale');
    const evidence = el('input', undefined, 'field'); evidence.type = 'url'; evidence.maxLength = 500;
    evidence.placeholder = 'Optional public evidence URL (HTTP or HTTPS)'; evidence.setAttribute('aria-label', 'Appeal evidence URL');
    const submit = el('button', 'Submit appeal', 'btn'); submit.type = 'submit';
    const message = el('div', '', 'message hidden'); message.setAttribute('role', 'status'); message.setAttribute('aria-live', 'polite');
    form.append(fieldLabel('Appeal rationale (10–4,000 characters)', rationale), fieldLabel('Evidence URL (optional)', evidence), submit, message);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      let payload;
      try { payload = buildAppealPayload(rationale.value, evidence.value); }
      catch (error) { message.className = 'message error'; statusText(message, error.message, 'alert'); return; }
      submit.disabled = true; message.className = 'message'; statusText(message, 'Submitting appeal for human review…', 'status');
      try {
        const result = await api(appealUrl(dispute.id), {method:'POST', body:JSON.stringify(payload)});
        message.className = 'message success';
        statusText(message, result.message || 'Appeal recorded; source label and risk output were not changed.', 'status');
        await onChanged();
      } catch (error) {
        message.className = 'message error'; statusText(message, error?.message || 'Appeal could not be submitted.', 'alert');
      } finally { submit.disabled = false; }
    });
    return form;
  }

  function appealReviewForm(dispute, onChanged) {
    const form = el('form', undefined, 'grid'); form.style.gap = '8px';
    const rationale = el('textarea', undefined, 'field');
    rationale.required = true; rationale.minLength = 10; rationale.maxLength = 2000; rationale.rows = 2;
    rationale.placeholder = 'Required rationale. Reopen requests another human review; it does not edit the label.';
    rationale.setAttribute('aria-label', 'Appeal review rationale');
    const message = el('div', '', 'message hidden'); message.setAttribute('role', 'status'); message.setAttribute('aria-live', 'polite');
    const buttons = el('div', undefined, 'formrow');
    APPEAL_REVIEW_DECISIONS.forEach(decision => {
      const button = el('button', decision === 'reopen_review' ? 'Request new correction review' : 'Dismiss appeal', 'btn secondary');
      button.type = 'button'; button.dataset.appealDecision = decision; buttons.append(button);
    });
    form.append(fieldLabel('Appeal review rationale (10–2,000 characters)', rationale), buttons, message);
    form.addEventListener('click', event => {
      const button = event.target.closest('[data-appeal-decision]');
      if (!button) return;
      event.preventDefault();
      let payload;
      try { payload = buildAppealReviewPayload(button.dataset.appealDecision, rationale.value); }
      catch (error) { message.className = 'message error'; statusText(message, error.message, 'alert'); return; }
      buttons.querySelectorAll('button').forEach(item => { item.disabled = true; });
      message.className = 'message'; statusText(message, 'Saving appeal decision…', 'status');
      api(appealReviewUrl(dispute.id), {method:'POST', body:JSON.stringify(payload)}).then(async result => {
        message.className = 'message success';
        statusText(message, result.notice || 'Appeal decision recorded; labels and risk output remain unchanged.', 'status');
        await onChanged();
      }).catch(error => {
        message.className = 'message error'; statusText(message, error?.message || 'Appeal decision could not be saved.', 'alert');
        buttons.querySelectorAll('button').forEach(item => { item.disabled = false; });
      });
    });
    return form;
  }

  function reviewControls(dispute, onChanged) {
    const details = el('details', undefined, 'mt');
    details.append(el('summary', 'Review report', 'btn secondary'));
    const form = el('form', undefined, 'grid');
    form.style.gap = '8px';
    const rationale = el('textarea', undefined, 'field');
    rationale.required = true; rationale.minLength = 10; rationale.maxLength = 2000; rationale.rows = 2;
    rationale.placeholder = 'Required rationale for this review decision.';
    rationale.setAttribute('aria-label', 'Admin review rationale');
    const message = el('div', '', 'message hidden');
    message.setAttribute('role', 'status'); message.setAttribute('aria-live', 'polite');
    const buttons = el('div', undefined, 'formrow');
    REVIEW_DECISIONS.forEach(decision => {
      const button = el('button', decision.replaceAll('_', ' '), 'btn secondary');
      button.type = 'button'; button.dataset.reviewDecision = decision;
      button.disabled = decision === 'start_review' && String(dispute.status).toLowerCase() !== 'new';
      buttons.append(button);
    });
    form.append(fieldLabel('Review rationale (10–2,000 characters)', rationale), buttons, message);
    form.addEventListener('click', event => {
      const button = event.target.closest('[data-review-decision]');
      if (!button || button.disabled) return;
      event.preventDefault();
      (async () => {
        let payload;
        try { payload = buildReviewPayload(button.dataset.reviewDecision, rationale.value); }
        catch (error) { message.className = 'message error'; statusText(message, error.message, 'alert'); return; }
        const enabled = buttons.querySelectorAll('button:enabled');
        enabled.forEach(x => { x.disabled = true; });
        message.className = 'message'; statusText(message, 'Saving review decision…', 'status');
        try {
          const result = await api(reviewUrl(dispute.id), {method:'POST', body: JSON.stringify(payload)});
          message.className = 'message success';
          statusText(message, (result.notice || 'Review decision recorded.') + ' Label changed: ' + String(result.label_changed === true), 'status');
          await onChanged();
        } catch (error) {
          message.className = 'message error';
          statusText(message, error && error.message ? error.message : 'Review decision could not be saved.', 'alert');
          enabled.forEach(x => { x.disabled = false; });
        }
      })();
    });
    details.append(form);
    return details;
  }

  let board;
  let refreshVersion = 0;
  async function refreshDisputes() {
    if (!board) return;
    const refresh = board.querySelector('[data-dispute-refresh]');
    const status = board.querySelector('[data-dispute-status]');
    const list = board.querySelector('[data-dispute-list]');
    if (!list) return;
    const version = ++refreshVersion;
    if (refresh) refresh.disabled = true;
    status.className = 'message';
    statusText(status, 'Loading correction reports…', 'status');
    try {
      const payload = await api(disputesUrl());
      if (version !== refreshVersion) return;
      const items = visibleDisputes(payload);
      if (!items) throw new Error('The correction report list is unavailable.');
      list.replaceChildren();
      if (!items.length) list.append(el('p', 'No correction reports were returned for this account or tenant.', 'empty'));
      else items.forEach(item => list.append(renderDispute(item, typeof signedInUser !== 'undefined' && signedInUser?.role === 'super_admin')));
      status.className = 'message success';
      statusText(status, 'Loaded ' + items.length + ' server-visible correction report(s).', 'status');
    } catch (error) {
      if (version !== refreshVersion) return;
      list.replaceChildren();
      status.className = 'message error';
      statusText(status, error && error.message ? error.message : 'Correction reports could not be loaded.', 'alert');
    } finally { if (refresh && version === refreshVersion) refresh.disabled = false; }
  }

  function install() {
    const page = document.querySelector('[data-page="labels"]');
    if (page && !page.querySelector('[data-label-dispute-board]')) {
      board = el('section', undefined, 'card mt');
      board.dataset.labelDisputeBoard = '';
      const head = el('div', undefined, 'sectionhead');
      head.append(el('div', undefined));
      head.firstChild.append(el('h2', 'Attribution correction reports'),
        el('small', 'The server returns only reports visible to your account. Review actions do not change labels or risk outputs.'));
      const refresh = el('button', 'Refresh reports', 'btn secondary');
      refresh.type = 'button'; refresh.dataset.disputeRefresh = '';
      const status = el('div', '', 'message hidden'); status.dataset.disputeStatus = '';
      status.setAttribute('role', 'status'); status.setAttribute('aria-live', 'polite');
      const list = el('div', undefined); list.dataset.disputeList = '';
      refresh.addEventListener('click', refreshDisputes);
      board.append(head, refresh, status, list);
      page.append(board);
    } else if (page) board = page.querySelector('[data-label-dispute-board]');
    const labels = document.getElementById('wLabels');
    if (labels) {
      if (typeof MutationObserver === 'function' && !labels.dataset.disputeObserver) {
        labels.dataset.disputeObserver = 'true';
        new MutationObserver(addWalletForm).observe(labels, {childList:true});
      }
      addWalletForm();
    }
  }

  globalThis.labelDisputeUi = {disputeUrl, disputesUrl, disputeEventsUrl, reviewUrl, appealUrl, appealReviewUrl,
    buildDisputePayload, buildReviewPayload, buildAppealPayload, buildAppealReviewPayload,
    visibleDisputes, reviewable, appealable, refreshDisputes, install};
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, {once:true});
    else install();
  }
}());
