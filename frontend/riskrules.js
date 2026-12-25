// AMLPro: organisation risk rules (Screening page). Super Admins edit; everyone sees the active rules.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const DIR = {in: 'received from', out: 'sent to', both: 'received from or sent to'};
  let state = {items: [], templates: [], categories: [], can_edit: false}, armed = null;

  function describe(r) {
    return `${DIR[r.direction] || r.direction} ${r.categories.join(' / ')}` +
      (r.min_amount ? `, at least ${r.min_amount}${r.asset ? ' ' + r.asset : ''}` : (r.asset ? ` (${r.asset} only)` : ', any amount'));
  }

  function listHtml(d) {
    if (!d.items.length) return '<p class="hint">No rules yet.' + (d.can_edit ? ' Start from a template above.' : '') + '</p>';
    return '<div class="tablewrap"><table><thead><tr><th>Rule</th><th>Condition</th><th>Severity</th><th>Status</th>' + (d.can_edit ? '<th></th>' : '') +
      '</tr></thead><tbody>' + d.items.map(r => `<tr><td>${e(r.name)}</td><td>${e(describe(r))}</td>` +
        `<td><span class="badge ${r.severity === 'critical' || r.severity === 'high' ? 'b-bad' : r.severity === 'medium' ? 'b-warn' : ''}">${e(r.severity)}</span></td>` +
        `<td>${r.enabled ? 'On' : '<span class="hint">Off</span>'}</td>` +
        (d.can_edit ? `<td class="formrow"><button class="btn secondary sm" type="button" data-rr="toggle" data-id="${e(r.id)}">${r.enabled ? 'Turn off' : 'Turn on'}</button>` +
          `<button class="btn secondary sm" type="button" data-rr="delete" data-id="${e(r.id)}">${armed === r.id ? 'Confirm delete' : 'Delete'}</button></td>` : '') +
        '</tr>').join('') + '</tbody></table></div>';
  }

  function render() {
    el('rrList').innerHTML = listHtml(state);
    if (!state.can_edit) return;
    el('rrTemplates').innerHTML = '<span class="hint">Templates:</span>' + state.templates.map((t, i) =>
      `<button class="btn secondary sm" type="button" data-rr-template="${i}">+ ${e(t.name)}</button>`).join('');
    if (!el('rrCats').dataset.ready) {
      el('rrCats').innerHTML = state.categories.map(c => `<label class="hint"><input type="checkbox" value="${e(c)}"> ${e(c)}</label>`).join('');
      el('rrCats').dataset.ready = '1';
    }
  }

  async function load() {
    if (!el('rrList')) return;
    try { state = await api('/api/v1/risk-rules'); render(); }
    catch (err) { el('rrList').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  function show(text, kind) { const m = el('rrMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  async function save(body) {
    try { await api('/api/v1/risk-rules', {method: 'POST', body: JSON.stringify(body)}); show(`Rule "${body.name}" added.`, 'success'); load(); }
    catch (err) { show(err.message, 'error'); }
  }

  function formBody() {
    return {name: el('rrName').value.trim(), direction: el('rrDirection').value, min_amount: el('rrMin').value.trim() || null,
      asset: el('rrAsset').value.trim(), severity: el('rrSeverity').value,
      categories: [...el('rrCats').querySelectorAll('input:checked')].map(x => x.value)};
  }

  // S9.5.02: a sentence fills the form; nothing is saved here.
  async function runDraft() {
    try {
      const d = await api('/api/v1/rule-drafts', {method: 'POST', body: JSON.stringify({kind: 'risk', text: el('rrDraftText').value.trim()})}), r = d.rule;
      if (r) {
        el('rrName').value = r.name; el('rrDirection').value = r.direction; el('rrMin').value = r.min_amount || ''; el('rrAsset').value = r.asset;
        if (r.severity) el('rrSeverity').value = r.severity;
        el('rrCats').querySelectorAll('input').forEach(x => { x.checked = r.categories.includes(x.value); });
      }
      el('rrDraftOut').innerHTML = globalThis.customRulesUi.draftHtml(d);
    } catch (err) { el('rrDraftOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  // S6.16: how many recent screenings a draft rule would have flagged, next to the active rules.
  function backtestHtml(r) {
    const line = (label, x) => `<li><b>${e(label)}:</b> ${e(x.addresses_flagged)} of ${e(x.addresses_in_sample)} screened address(es) flagged ` +
      `(${e(x.hits)} hit(s); critical ${e(x.hits_by_severity.critical)}, high ${e(x.hits_by_severity.high)}, medium ${e(x.hits_by_severity.medium)}, low ${e(x.hits_by_severity.low)})</li>`;
    return '<ul>' + line('This draft', r.draft) + line('Active rules today', r.active_rules) + '</ul>' +
      `<small>${e(r.draft.note)}${r.draft.sample_since ? ' Sample since ' + e(r.draft.sample_since) + '.' : ''}</small>`;
  }

  async function runBacktest() {
    const body = formBody();
    if (!body.name || !body.categories.length) return show('Give the rule a name and pick at least one category to test it.', 'error');
    try { const r = await api('/api/v1/risk-rules/backtest', {method: 'POST', body: JSON.stringify({rule: body})}); el('rrMsg').className = 'message'; el('rrMsg').innerHTML = backtestHtml(r); }
    catch (err) { show(err.message, 'error'); }
  }

  async function click(ev) {
    if (ev.target.closest('#rrBacktest')) return runBacktest();
    const t = ev.target.closest('[data-rr-template]');
    if (t) return save(state.templates[Number(t.dataset.rrTemplate)]);
    const b = ev.target.closest('[data-rr]');
    if (!b) return;
    const rule = state.items.find(r => r.id === b.dataset.id);
    if (!rule) return;
    try {
      if (b.dataset.rr === 'toggle') {
        const {id, created_by, created_at, ...rest} = rule;
        await api(`/api/v1/risk-rules/${encodeURIComponent(rule.id)}`, {method: 'PUT', body: JSON.stringify({...rest, enabled: !rule.enabled})});
      } else {
        if (armed !== rule.id) { armed = rule.id; return render(); }
        armed = null;
        await api(`/api/v1/risk-rules/${encodeURIComponent(rule.id)}`, {method: 'DELETE'});
      }
    } catch (err) { show(err.message, 'error'); }
    load();
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('rrCard')) return;
    el('rrCard').addEventListener('click', click);
    el('rrForm').insertAdjacentHTML('beforebegin', '<div class="formrow"><input class="field" id="rrDraftText" maxlength="400" placeholder="Describe a rule in English, for example: flag high when more than 1 ETH is received from a mixer" aria-label="Describe a rule in English" style="flex:1;min-width:220px"><button class="btn secondary" type="button" id="rrDraft">Write a draft</button></div><div id="rrDraftOut" aria-live="polite"></div>');
    el('rrDraft').addEventListener('click', runDraft);
    el('rrForm').addEventListener('submit', ev => {
      ev.preventDefault();
      const body = formBody();
      if (!body.name || !body.categories.length) return show('Give the rule a name and pick at least one category.', 'error');
      save(body);
    });
    const onPage = () => { if ((location.hash || '').slice(1) === 'screen' && typeof signedInUser !== 'undefined' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.riskRulesUx = {describe, listHtml, backtestHtml};
}());
