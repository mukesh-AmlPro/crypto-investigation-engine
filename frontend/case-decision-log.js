// S8.8: authenticated case decision history and designated reviewer sign-off.
'use strict';
(function () {
  const API = id => '/api/v1/cases/' + encodeURIComponent(String(id));
  const decisionsUrl = id => API(id) + '/decisions';
  const submitUrl = id => API(id) + '/decisions';
  const reviewUrl = (id, decisionId) => API(id) + '/decisions/' + encodeURIComponent(String(decisionId)) + '/review';

  function reviewLabel(item) {
    if (!item || item.origin === 'legacy_snapshot' || item.review_status === 'not_recorded')
      return 'Not recorded (legacy snapshot)';
    if (item.review_status === 'approved') return 'Approved';
    if (item.review_status === 'returned') return 'Returned';
    if (item.review_status === 'pending') return 'Awaiting reviewer sign-off';
    return 'Review status unavailable';
  }
  function closureHint(caseData, current) {
    if (!current || caseData.status === 'closed') return '';
    const reviewer = caseData.reviewer_user_id;
    if (current.origin !== 'analyst' || !current.actor_user_id || current.review_status === 'returned')
      return 'Before closing, record a new analyst decision and obtain independent reviewer approval.';
    if (!reviewer || reviewer === current.actor_user_id)
      return 'Before closing, ask a Super Admin to designate a reviewer other than the decision author.';
    if (current.review_status === 'pending')
      return 'The designated reviewer must approve the latest decision before this case can close.';
    if (current.review_status === 'approved' && current.review?.reviewer_user_id === reviewer)
      return '';
    return 'The current reviewer has not approved the latest decision. Record a new decision for review before closing.';
  }
  function actorLabel(item) {
    if (!item || item.origin === 'legacy_snapshot' || !item.actor_user_id)
      return 'Actor not recorded (legacy snapshot)';
    return item.actor_email || 'Actor identity unavailable';
  }
  function timeLabel(item) {
    if (!item || item.origin === 'legacy_snapshot' || !item.created_at)
      return 'Time not recorded (legacy snapshot)';
    return String(item.created_at);
  }
  function listItems(payload) {
    if (!payload || typeof payload !== 'object' || !Array.isArray(payload.items)) return null;
    return payload.items.filter(item => item && typeof item === 'object' && !Array.isArray(item));
  }
  function decisionPayload(decision, rationale, choices) {
    const reason = typeof rationale === 'string' ? rationale.trim() : '';
    if (typeof decision !== 'string' || !decision.trim() || !Array.isArray(choices) || !choices.includes(decision)) throw new Error('Choose a decision returned by the server.');
    if (reason.length < 5 || reason.length > 5000) throw new Error('Decision rationale must be 5–5,000 characters.');
    return {decision:decision.trim(), rationale:reason};
  }
  function reviewPayload(outcome, rationale) {
    const reason = typeof rationale === 'string' ? rationale.trim() : '';
    if (!['approved', 'returned'].includes(outcome)) throw new Error('Choose approved or returned.');
    if (reason.length < 5 || reason.length > 5000) throw new Error('Reviewer rationale must be 5–5,000 characters.');
    return {outcome, rationale:reason};
  }
  function errorMessage(error, action) {
    if (error && error.status === 401) return 'Your session has ended. Sign in again to view or update this case.';
    if (error && error.status === 403) return 'The server denied this action for the current account. No case decision was changed.';
    if (error && error.status === 404) return 'This case or decision is not available to the current account.';
    return error && error.message ? error.message : action + ' could not be completed.';
  }
  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = String(text);
    if (cls) node.className = cls;
    return node;
  }
  function labelled(label, control) {
    const node = el('label', undefined, 'hint');
    node.append(el('span', label), control);
    return node;
  }

  let panel = null, sequence = 0;
  function isCurrent(id, version) {
    return version === sequence && typeof selectedCaseId !== 'undefined' && selectedCaseId === id;
  }
  function ensurePanel() {
    if (panel && panel.isConnected) return panel;
    const current = document.getElementById('cdCurrent');
    const anchor = current && current.closest('.card');
    const detail = document.getElementById('caseDetail');
    if (!anchor || !detail) return null;
    panel = el('section', undefined, 'card mt');
    panel.id = 'caseDecisionLog';
    panel.setAttribute('aria-labelledby', 'caseDecisionLogTitle');
    panel.style.gridColumn = '1 / -1';
    const heading = el('div', undefined, 'sectionhead');
    const titleWrap = el('div');
    const title = el('h3', 'Case decision history'); title.id = 'caseDecisionLogTitle';
    titleWrap.append(title);
    titleWrap.append(el('small', 'Append-only decisions and reviewer sign-off returned by the case API.'));
    heading.append(titleWrap);
    const refresh = el('button', 'Refresh history', 'btn secondary');
    refresh.type = 'button'; refresh.dataset.action = 'refresh';
    panel.append(heading, refresh);
    const status = el('div', 'Open a case to load its decision history.', 'message hidden');
    status.dataset.role = 'status'; status.setAttribute('role', 'status'); status.setAttribute('aria-live', 'polite');
    const history = el('div'); history.dataset.role = 'history';
    const decisionFormHost = el('div'); decisionFormHost.dataset.role = 'decision-form';
    const reviewFormHost = el('div'); reviewFormHost.dataset.role = 'review-form';
    panel.append(status, decisionFormHost, history, reviewFormHost);
    anchor.after(panel);
    panel.addEventListener('click', event => {
      if (event.target.closest('[data-action="refresh"]')) loadCurrent();
    });
    return panel;
  }
  function textStatus(text, kind) {
    const status = panel && panel.querySelector('[data-role="status"]');
    if (!status) return;
    status.className = 'message' + (kind === 'error' ? ' error' : kind === 'success' ? ' success' : '');
    status.textContent = text;
    status.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  }
  function appendDecisionForm(host, id, choices, editable) {
    host.replaceChildren();
    if (!editable) {
      host.append(el('p', 'Decision entry is unavailable for this case state or current account; server permissions remain authoritative.', 'hint'));
      return;
    }
    if (!Array.isArray(choices) || !choices.length) {
      host.append(el('p', 'Decision options are unavailable from the case API; no decision was submitted.', 'hint'));
      return;
    }
    const form = el('form', undefined, 'grid mt');
    form.style.gap = '8px';
    const select = el('select', undefined, 'field'); select.required = true;
    select.setAttribute('aria-label', 'Case decision');
    select.append(el('option', 'Select a decision'));
    select.firstChild.value = '';
    choices.forEach(value => { const option = el('option', value); option.value = value; select.append(option); });
    const rationale = el('textarea', undefined, 'field');
    rationale.required = true; rationale.minLength = 5; rationale.maxLength = 5000; rationale.rows = 3;
    rationale.setAttribute('aria-label', 'Decision rationale');
    rationale.placeholder = 'Explain the basis for this case decision.';
    const button = el('button', 'Append decision', 'btn'); button.type = 'submit';
    const feedback = el('div', '', 'hint'); feedback.setAttribute('aria-live', 'polite');
    form.append(el('h4', 'Record a decision'), labelled('Decision', select),
      labelled('Rationale (5–5,000 characters)', rationale), button, feedback);
    const version = sequence;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (button.disabled || !isCurrent(id, version)) return;
      let body;
      try { body = decisionPayload(select.value, rationale.value, choices); }
      catch (error) { feedback.textContent = error.message; feedback.setAttribute('role', 'alert'); return; }
      button.disabled = true; feedback.textContent = 'Appending decision…'; feedback.setAttribute('role', 'status');
      try {
        await api(submitUrl(id), {method:'POST', body:JSON.stringify(body)});
        if (!isCurrent(id, version)) return;
        rationale.value = '';
        textStatus('Decision appended to the case history.', 'success');
        await load(id);
      } catch (error) { feedback.textContent = errorMessage(error, 'Decision update'); feedback.setAttribute('role', 'alert'); }
      finally { button.disabled = false; }
    });
    host.append(form);
  }
  function appendReviewForm(host, id, item, reviewer, currentId) {
    host.replaceChildren();
    const eligible = item && item.id === currentId && item.origin === 'analyst' &&
      item.review_status === 'pending' && item.actor_user_id && item.actor_user_id !== reviewer;
    if (!eligible) {
      host.append(el('p', 'Reviewer sign-off is available only to the designated, distinct reviewer for the current analyst decision.', 'hint'));
      return;
    }
    const details = el('details', undefined, 'mt');
    details.append(el('summary', 'Review current decision', 'btn secondary'));
    const form = el('form', undefined, 'grid mt'); form.style.gap = '8px';
    const select = el('select', undefined, 'field'); select.setAttribute('aria-label', 'Reviewer outcome');
    for (const outcome of ['approved', 'returned']) { const option = el('option', outcome === 'approved' ? 'Approve' : 'Return for revision'); option.value = outcome; select.append(option); }
    const rationale = el('textarea', undefined, 'field'); rationale.required = true;
    rationale.minLength = 5; rationale.maxLength = 5000; rationale.rows = 3;
    rationale.setAttribute('aria-label', 'Reviewer rationale');
    rationale.placeholder = 'Explain the review outcome.';
    const button = el('button', 'Save reviewer sign-off', 'btn secondary'); button.type = 'submit';
    const feedback = el('div', '', 'hint'); feedback.setAttribute('aria-live', 'polite');
    form.append(labelled('Outcome', select), labelled('Rationale (5–5,000 characters)', rationale), button, feedback);
    const version = sequence;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (button.disabled || !isCurrent(id, version)) return;
      let body;
      try { body = reviewPayload(select.value, rationale.value); }
      catch (error) { feedback.textContent = error.message; feedback.setAttribute('role', 'alert'); return; }
      button.disabled = true; feedback.textContent = 'Saving reviewer sign-off…'; feedback.setAttribute('role', 'status');
      try {
        await api(reviewUrl(id, item.id), {method:'POST', body:JSON.stringify(body)});
        if (!isCurrent(id, version)) return;
        textStatus('Reviewer sign-off appended to the case history.', 'success');
        await load(id);
      } catch (error) { feedback.textContent = errorMessage(error, 'Reviewer sign-off'); feedback.setAttribute('role', 'alert'); }
      finally { button.disabled = false; }
    });
    details.append(form); host.append(details);
  }
  function renderItem(item, currentId) {
    const article = el('article', undefined, 'card mt');
    const current = item.id && item.id === currentId;
    article.append(el('h4', (item.decision || 'Decision unavailable') + (current ? ' · Current' : '')));
    article.append(el('p', 'Origin: ' + (item.origin === 'legacy_snapshot' ? 'Legacy snapshot' : item.origin === 'analyst' ? 'Analyst decision' : 'Unavailable')));
    article.append(el('p', 'Recorded by: ' + actorLabel(item), 'hint'));
    article.append(el('p', 'Recorded at: ' + timeLabel(item), 'hint'));
    article.append(el('p', 'Decision rationale: ' + (typeof item.rationale === 'string' && item.rationale ? item.rationale : 'Unavailable'), 'hint'));
    article.append(el('p', 'Reviewer status: ' + reviewLabel(item), 'hint'));
    if (item.review && typeof item.review === 'object') {
      article.append(el('p', 'Reviewer: ' + (item.review.reviewer_email || 'Identity unavailable'), 'hint'));
      article.append(el('p', 'Reviewed at: ' + (item.review.reviewed_at || 'Time unavailable'), 'hint'));
      article.append(el('p', 'Outcome: ' + (item.review.outcome || 'Unavailable'), 'hint'));
      article.append(el('p', 'Reviewer rationale: ' + (item.review.rationale || 'Unavailable'), 'hint'));
    }
    return article;
  }
  function renderHistory(host, items, currentId) {
    host.replaceChildren();
    if (!items.length) {
      host.append(el('p', 'No decisions have been recorded for this case.', 'empty'));
      return;
    }
    const list = el('ol');
    items.forEach(item => list.append(renderItem(item, currentId)));
    host.append(list);
  }
  async function load(id) {
    if (!id || !isCurrent(id, sequence)) return;
    const root = ensurePanel();
    if (!root) return;
    const requestId = ++sequence;
    const status = root.querySelector('[data-role="status"]');
    const history = root.querySelector('[data-role="history"]');
    const decisionHost = root.querySelector('[data-role="decision-form"]');
    const reviewHost = root.querySelector('[data-role="review-form"]');
    const refresh = root.querySelector('[data-action="refresh"]');
    if (refresh) refresh.disabled = true;
    textStatus('Loading decision history…', 'info');
    history.replaceChildren(); decisionHost.replaceChildren(); reviewHost.replaceChildren();
    try {
      const [caseData, payload, links] = await Promise.all([
        api(API(id)), api(decisionsUrl(id)), api(API(id) + '/links')
      ]);
      if (!isCurrent(id, requestId)) return;
      const items = listItems(payload);
      if (!items) throw Object.assign(new Error('Decision history is unavailable because the API response was incomplete.'), {status:502});
      renderHistory(history, items, payload.current_decision_id);
      const isAdmin = typeof signedInUser !== 'undefined' && signedInUser && signedInUser.role === 'super_admin';
      const canEdit = caseData.can_edit === true && caseData.status !== 'closed' &&
        (isAdmin || (typeof signedInUser !== 'undefined' && signedInUser &&
          [caseData.owner_user_id, caseData.assigned_user_id].includes(signedInUser.id)));
      appendDecisionForm(decisionHost, id, Array.isArray(links.decisions) ? links.decisions : [], canEdit);
      const userId = typeof signedInUser !== 'undefined' && signedInUser ? signedInUser.id : '';
      const reviewer = caseData.reviewer_user_id === userId ? userId : '';
      const current = items.find(item => item && item.id === payload.current_decision_id);
      if (reviewer && current) appendReviewForm(reviewHost, id, current, reviewer, payload.current_decision_id);
      else {
        reviewHost.replaceChildren();
        if (current && current.origin === 'legacy_snapshot')
          reviewHost.append(el('p', 'Legacy snapshots cannot receive reviewer sign-off because actor attribution was not recorded.', 'hint'));
        else if (current && current.id === payload.current_decision_id && current.review_status === 'pending')
          reviewHost.append(el('p', 'Reviewer sign-off is pending. Only the distinct reviewer currently designated on this case may approve or return this decision.', 'hint'));
      }
      const hint = closureHint(caseData, current);
      if (hint) reviewHost.append(el('p', hint, 'hint'));
      status.className = 'message hidden';
      status.textContent = items.length ? 'Loaded ' + items.length + ' decision record(s) in server order.' : 'No decision history yet.';
      status.setAttribute('role', 'status');
    } catch (error) {
      if (!isCurrent(id, requestId)) return;
      history.replaceChildren(); decisionHost.replaceChildren(); reviewHost.replaceChildren();
      textStatus(errorMessage(error, 'Decision history'), 'error');
    } finally {
      if (refresh && isCurrent(id, requestId)) refresh.disabled = false;
    }
  }
  function loadCurrent() {
    if (typeof selectedCaseId !== 'undefined' && selectedCaseId) return load(selectedCaseId);
  }
  function install() {
    ensurePanel();
    const currentOpen = globalThis.openCase;
    if (typeof currentOpen === 'function' && !currentOpen.__s88DecisionWrapped) {
      const wrapped = async function (id, ...args) {
        const result = await currentOpen.call(this, id, ...args);
        await load(id || (typeof selectedCaseId !== 'undefined' ? selectedCaseId : ''));
        return result;
      };
      wrapped.__s88DecisionWrapped = true;
      globalThis.openCase = wrapped;
    }
  }
  const testApi = {decisionsUrl, submitUrl, reviewUrl, reviewLabel, actorLabel, timeLabel,
    listItems, decisionPayload, reviewPayload, errorMessage, closureHint};
  globalThis.caseDecisionLogUi = testApi;
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, {once:true});
    else install();
  }
}());
