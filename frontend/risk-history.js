// S7.11 wallet risk history view. This uses saved server records only;
// it never recalculates scores or suggests identity or wrongdoing.
'use strict';
(function () {
  const LIMIT = 20;
  const unavailable = 'Unavailable (not returned)';
  const valueText = value => value === null || value === undefined || value === '' ? unavailable : String(value);

  function historyUrl(network, address, scope) {
    return '/api/v1/risk-rules/history/' + encodeURIComponent(String(network)) + '/' +
      encodeURIComponent(String(address)) + '?limit=' + LIMIT +
      (scope === 'transaction' ? '&scope=transaction' : '');
  }

  function changeSummary(changes) {
    if (changes === null || changes === undefined) return 'No previous saved assessment was returned for comparison.';
    if (typeof changes !== 'object' || Array.isArray(changes) || typeof changes.changed !== 'boolean') return 'Change comparison is unavailable.';
    if (changes.changed === false) return 'No recorded differences from the previous saved assessment.';
    const parts = [];
    const scalar = changes.score_changes;
    if (scalar && typeof scalar === 'object' && !Array.isArray(scalar)) {
      for (const key of ['score', 'band', 'methodology_version']) {
        const entry = scalar[key];
        if (entry && typeof entry === 'object') parts.push(key + ' changed from ' + valueText(entry.from) + ' to ' + valueText(entry.to));
      }
    }
    if (Array.isArray(changes.factor_changes) && changes.factor_changes.length) {
      const factors = changes.factor_changes.filter(x => x && typeof x === 'object' && typeof x.factor === 'string')
        .map(x => {
          const detail = x.changes && typeof x.changes === 'object' && !Array.isArray(x.changes)
            ? Object.entries(x.changes).map(([field, value]) => value && typeof value === 'object'
              ? field + ' changed from ' + valueText(value.from) + ' to ' + valueText(value.to)
              : field + ' changed').join('; ')
            : '';
          return detail ? x.factor + ' (' + detail + ')' : x.factor + ' (factor entry added, removed, or changed)';
        });
      if (factors.length) parts.push('Recorded factor changes: ' + factors.join(', '));
    }
    if (changes.overrides_changed === true) parts.push('Recorded overrides changed.');
    if (changes.floors_changed === true) parts.push('Recorded floors changed.');
    if (Array.isArray(changes.details_changes)) {
      for (const item of changes.details_changes) {
        if (item && typeof item.field === 'string') {
          parts.push(item.field + ' changed from ' + valueText(JSON.stringify(item.from)) +
            ' to ' + valueText(JSON.stringify(item.to)));
        }
      }
    }
    return parts.length ? parts.join(' ') : 'The API reports a change; its details were not returned.';
  }

  function historyViewModel(profile, response, scope) {
    const assessmentScope = scope === 'transaction' ? 'transaction' : 'wallet';
    const label = assessmentScope === 'transaction' ? 'transaction' : 'wallet profile';
    const saved = profile && profile.risk_history;
    let currentStatus;
    if (saved && saved.status === 'recorded') currentStatus = 'The current ' + label + ' assessment was recorded in history.';
    else if (saved && saved.status === 'unavailable') currentStatus = saved.warning || 'The current ' + label + ' assessment could not be saved to history.';
    else currentStatus = 'The response did not report whether this ' + label + ' assessment was saved.';
    if (!response || typeof response !== 'object' || Array.isArray(response) || !Array.isArray(response.items)) {
      return {currentStatus, scope: assessmentScope, label, status: 'unavailable', message: 'Risk assessment history is unavailable because the API did not return a history list.', entries: []};
    }
    const entries = response.items.map(raw => {
      const item = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
      const score = typeof item.score === 'number' && Number.isFinite(item.score) ? String(item.score) : unavailable;
      const factors = Array.isArray(item.factors) ? item.factors.filter(x => x && typeof x === 'object').map(f => ({
        name: valueText(f.factor),
        score: f.available === false ? 'Unavailable' : valueText(f.score),
        contribution: valueText(f.contribution),
        weight: valueText(f.weight),
        explanation: valueText(f.explanation),
        evidence: valueText(f.evidence)
      })) : [];
      return {
        id: valueText(item.id),
        createdAt: valueText(item.created_at),
        score,
        band: valueText(item.band),
        methodology: valueText(item.methodology_version),
        change: changeSummary(item.changes_from_previous),
        factors,
        overrides: Array.isArray(item.overrides) ? item.overrides : [],
        floors: Array.isArray(item.floors) ? item.floors : [],
        validUntil: typeof item.valid_until === 'string' ? item.valid_until : null,
        expired: item.expired === true
      };
    });
    return {
      currentStatus, scope: assessmentScope, label,
      status: 'loaded',
      entries,
      note: valueText(response.note),
      hasMore: response.has_more === true,
      validity: validityText(response.current_assessment_valid, response.validity_days)
    };
  }

  // S7.19.03: whether the newest saved assessment is still within its validity period.
  function validityText(current, days) {
    const period = Number.isInteger(days) && days > 0 ? ' Saved assessments are valid for ' + days + ' days.' : '';
    if (current === true) return 'The newest saved assessment is still valid.' + period;
    if (current === false) return 'The newest saved assessment has expired. Look the address up again for a current result.' + period;
    return null;
  }

  function entryValidity(entry) {
    if (!entry.validUntil) return null;
    return (entry.expired ? 'Expired on ' : 'Valid until ') + entry.validUntil;
  }

  // S7.19.02: was the address on an ingested sanctions list on a past date, by AMLPro's own sync history.
  function asOfUrl(address, date) {
    return '/api/v1/intel/sanctions/as-of?address=' + encodeURIComponent(String(address)) + '&date=' + encodeURIComponent(String(date));
  }

  function asOfText(response) {
    if (!response || typeof response !== 'object' || typeof response.status !== 'string') return 'The answer could not be read.';
    const date = valueText(response.date);
    const matches = Array.isArray(response.matches) ? response.matches.filter(m => m && m.listed_on_date === true) : [];
    let text;
    if (response.status === 'listed') {
      text = 'Listed on ' + date + ': ' + (matches.map(m => valueText(m.source) + (m.entity_name ? ' (' + m.entity_name + ')' : '') +
        ', seen by AMLPro from ' + valueText(m.seen_by_amlpro_from)).join('; ') || 'a list match was returned') + '.';
    } else if (response.status === 'unknown') {
      text = 'Unknown: ' + date + ' is before AMLPro first read the lists (' + valueText(response.amlpro_first_sync) + ').';
    } else if (response.status === 'not listed in ingested lists') {
      text = 'Not on the lists AMLPro had read on ' + date + '. This does not show that it was never listed anywhere.';
    } else {
      text = 'Answer: ' + response.status + '.';
    }
    return response.note ? text + ' ' + response.note : text;
  }

  function asOfForm(address) {
    const details = document.createElement('details');
    details.className = 'mt';
    details.dataset.sanctionsAsOf = '';
    details.appendChild(textNode('summary', 'Sanctions status on a past date', 'btn secondary'));
    const form = document.createElement('form');
    form.className = 'formrow mt';
    const date = document.createElement('input');
    date.type = 'date'; date.className = 'field'; date.required = true; date.setAttribute('aria-label', 'Date');
    const submit = textNode('button', 'Check this date', 'btn secondary');
    submit.type = 'submit';
    const answer = textNode('p', 'Answers come from the lists AMLPro read and when it read them, not from the official designation date.', 'hint');
    answer.setAttribute('role', 'status');
    form.append(date, submit);
    details.append(form, answer);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date.value)) { answer.textContent = 'Choose a date.'; answer.className = 'message error'; return; }
      submit.disabled = true;
      try {
        answer.textContent = asOfText(await api(asOfUrl(address, date.value)));
        answer.className = 'hint';
      } catch (error) {
        answer.textContent = error && error.message ? error.message : 'The answer could not be loaded.';
        answer.className = 'message error';
      } finally { submit.disabled = false; }
    });
    return details;
  }

  function textNode(tag, text, className) {
    const el = document.createElement(tag);
    el.textContent = String(text);
    if (className) el.className = className;
    return el;
  }

  function renderModel(container, model) {
    container.replaceChildren();
    const statusRole = model.status === 'unavailable' ? 'alert' : 'status';
    const current = textNode('p', model.currentStatus, 'hint');
    current.setAttribute('role', model.currentStatus.includes('could not be saved') ? 'alert' : 'status');
    container.appendChild(current);
    if (model.status === 'unavailable') {
      const message = textNode('p', model.message, 'message error');
      message.setAttribute('role', statusRole);
      container.appendChild(message);
      return;
    }
    if (model.validity) container.appendChild(textNode('p', model.validity, model.validity.includes('expired') ? 'notice' : 'hint'));
    if (model.note && model.note !== unavailable) container.appendChild(textNode('p', model.note, 'hint'));
    if (model.hasMore) container.appendChild(textNode('p', 'More saved assessments exist; this view shows the latest ' + LIMIT + ' records.', 'notice'));
    if (!model.entries.length) {
      container.appendChild(textNode('p', 'No saved ' + model.label + ' assessments were returned. This does not show that it was never assessed; history starts only when an assessment is successfully saved.', 'hint'));
      return;
    }
    const list = document.createElement('ol');
    list.className = 'risk-history-list';
    model.entries.forEach(entry => {
      const li = document.createElement('li');
      li.className = 'card mt';
      li.appendChild(textNode('h4', entry.createdAt + ' · ' + entry.band + ' · score ' + entry.score));
      li.appendChild(textNode('p', 'Assessment ID: ' + entry.id, 'hint'));
      li.appendChild(textNode('p', 'Methodology: ' + entry.methodology, 'hint'));
      const valid = entryValidity(entry);
      if (valid) li.appendChild(textNode('p', valid, entry.expired ? 'notice' : 'hint'));
      li.appendChild(textNode('p', entry.change, 'hint'));
      if (entry.factors.length) {
        const details = document.createElement('details');
        details.appendChild(textNode('summary', 'Recorded factor details'));
        const factors = document.createElement('ul');
        entry.factors.forEach(factor => factors.appendChild(textNode('li',
          factor.name + ' · score ' + factor.score + ' · contribution ' + factor.contribution +
          ' · weight ' + factor.weight + ' · ' + factor.explanation + ' · evidence ' + factor.evidence)));
        details.appendChild(factors);
        li.appendChild(details);
      }
      if (entry.overrides.length) li.appendChild(textNode('p', 'Recorded overrides: ' + JSON.stringify(entry.overrides), 'hint'));
      if (entry.floors.length) li.appendChild(textNode('p', 'Recorded floors: ' + JSON.stringify(entry.floors), 'hint'));
      if (LEVELS.includes(entry.band) && entry.id !== unavailable && typeof api === 'function') li.appendChild(reviewForm(entry));
      list.appendChild(li);
    });
    container.appendChild(list);
  }

  const LEVELS = ['Low', 'Medium', 'High', 'Critical'];

  // S7.23: the request body of a review of one stored score, or the reason it cannot be sent. The server checks the same rules.
  function reviewBody(entry, verdict, proposedBand, reason) {
    if (!entry || !LEVELS.includes(entry.band)) return {error: 'This assessment has no band to review.'};
    const text = String(reason || '').trim();
    if (text.length < 10) return {error: 'Say why, in at least 10 characters.'};
    if (verdict === 'agree') return {body: {assessment_id: entry.id, verdict, reason: text}};
    if (verdict !== 'too_high' && verdict !== 'too_low') return {error: 'Choose whether you agree, or whether the band is too high or too low.'};
    const from = LEVELS.indexOf(entry.band), to = LEVELS.indexOf(proposedBand);
    if (to < 0) return {error: 'Name the band you would give.'};
    if (verdict === 'too_high' ? to >= from : to <= from) return {error: 'The band you name must be ' + (verdict === 'too_high' ? 'below ' : 'above ') + entry.band + '.'};
    return {body: {assessment_id: entry.id, verdict, proposed_band: proposedBand, reason: text}};
  }

  function reviewForm(entry) {
    const details = document.createElement('details');
    details.appendChild(textNode('summary', 'Review this score'));
    const form = document.createElement('form');
    form.className = 'formrow mt';
    const select = (name, label, options) => {
      const el = document.createElement('select');
      el.className = 'field'; el.name = name; el.setAttribute('aria-label', label);
      options.forEach(([value, text]) => { const o = textNode('option', text); o.value = value; el.appendChild(o); });
      return el;
    };
    const verdict = select('verdict', 'Does the band fit the evidence?', [['agree', 'The band fits'], ['too_high', 'Too high'], ['too_low', 'Too low']]);
    const band = select('band', 'Band you would give', [['', 'Band you would give'], ...LEVELS.filter(b => b !== entry.band).map(b => [b, b])]);
    const reason = document.createElement('input');
    reason.className = 'field'; reason.name = 'reason'; reason.maxLength = 1000; reason.placeholder = 'Why, on what evidence';
    reason.setAttribute('aria-label', 'Reason for your review');
    const submit = textNode('button', 'Record review', 'btn secondary');
    submit.type = 'submit';
    const message = textNode('p', 'A different band waits for a second person. The stored score is not changed.', 'hint');
    message.setAttribute('role', 'status');
    form.append(verdict, band, reason, submit);
    details.append(form, message);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const checked = reviewBody(entry, verdict.value, band.value, reason.value);
      if (checked.error) { message.textContent = checked.error; message.className = 'message error'; return; }
      submit.disabled = true;
      try {
        const saved = await api('/api/v1/risk-models/reviews', {method: 'POST', body: JSON.stringify(checked.body)});
        message.textContent = saved.status === 'awaiting_second_review' ? 'Recorded. It waits for a second person of your organisation.' : 'Recorded.';
        message.className = 'message success';
        form.remove();
      } catch (error) {
        message.textContent = error && error.message ? error.message : 'The review could not be recorded.';
        message.className = 'message error';
        submit.disabled = false;
      }
    });
    return details;
  }

  function profileNow() {
    return typeof W !== 'undefined' && W && W.profile ? W.profile : null;
  }

  function attach() {
    const host = document.getElementById('wRisk');
    const profile = profileNow();
    if (!host || !profile || !profile.network || !profile.address) return;
    const existing = host.querySelector('[data-risk-history-panel]');
    if (existing && existing.dataset.network === profile.network && existing.dataset.address === profile.address) return;
    if (existing) existing.remove();
    host.querySelectorAll('[data-sanctions-as-of]').forEach(el => el.remove());

    const details = document.createElement('details');
    details.className = 'mt';
    details.dataset.riskHistoryPanel = '';
    details.dataset.network = profile.network;
    details.dataset.address = profile.address;
    const summary = textNode('summary', 'Risk assessment history', 'btn secondary');
    const content = document.createElement('div');
    content.className = 'mt';
    content.appendChild(textNode('p', 'Open to load saved wallet profile assessments.', 'hint'));
    const refresh = textNode('button', 'Refresh history', 'btn secondary mt');
    refresh.type = 'button';
    refresh.hidden = true;
    details.append(summary, content, refresh);
    host.appendChild(details);
    if (!profile.tx_hash) host.appendChild(asOfForm(profile.address)).dataset.network = profile.network;
    let loading = false, loaded = false;
    const load = async () => {
      if (loading) return;
      loading = true;
      refresh.disabled = true;
      refresh.hidden = false;
      content.replaceChildren(textNode('p', 'Loading saved risk assessments…', 'hint'));
      content.firstChild.setAttribute('role', 'status');
      try {
        const response = await api(historyUrl(profile.network, profile.address));
        renderModel(content, historyViewModel(profile, response));
        loaded = true;
      } catch (_error) {
        content.replaceChildren(textNode('p', 'Risk assessment history could not be loaded. Retry when the risk history API is available.', 'message error'));
        content.firstChild.setAttribute('role', 'alert');
      } finally {
        loading = false;
        refresh.disabled = false;
      }
    };
    details.addEventListener('toggle', () => { if (details.open && !loaded) load(); });
    refresh.addEventListener('click', event => { event.preventDefault(); event.stopPropagation(); load(); });
  }

  function install() {
    const host = document.getElementById('wRisk');
    if (!host) return;
    if (typeof MutationObserver === 'function') new MutationObserver(attach).observe(host, {childList: true});
    attach();
  }

  function attachTransaction(transaction) {
    const host = document.getElementById('txRiskText');
    if (!host || !transaction || !transaction.network || !transaction.tx_hash) return;
    const previous = host.querySelector('[data-transaction-risk-history]');
    if (previous) previous.remove();
    const details = document.createElement('details');
    details.className = 'mt';
    details.dataset.transactionRiskHistory = '';
    const summary = textNode('summary', 'Transaction risk assessment history', 'btn secondary');
    const content = document.createElement('div');
    content.className = 'mt';
    content.appendChild(textNode('p', 'Open to load saved transaction risk assessments.', 'hint'));
    details.append(summary, content);
    host.appendChild(details);
    let loading = false, loaded = false;
    const load = async () => {
      if (loading) return;
      loading = true;
      content.replaceChildren(textNode('p', 'Loading saved transaction risk assessments…', 'hint'));
      content.firstChild.setAttribute('role', 'status');
      try {
        const response = await api(historyUrl(transaction.network, transaction.tx_hash, 'transaction'));
        renderModel(content, historyViewModel(transaction, response, 'transaction'));
        loaded = true;
      } catch (_error) {
        content.replaceChildren(textNode('p', 'Transaction risk history could not be loaded. Retry when the API is available.', 'message error'));
        content.firstChild.setAttribute('role', 'alert');
      } finally { loading = false; }
    };
    details.addEventListener('toggle', () => { if (details.open && !loaded) load(); });
  }

  globalThis.riskHistoryUi = {historyUrl, changeSummary, historyViewModel, renderModel, install, attachTransaction, reviewBody, validityText, entryValidity, asOfUrl, asOfText};
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, {once: true});
    else install();
  }
}());
