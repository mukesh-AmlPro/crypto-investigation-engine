(function () {
  'use strict';
  // Rule builder for one watched wallet (S6.16). Conditions read top to bottom: AND joins, OR starts a new group.
  const e = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const KINDS = {direction_in: 'Incoming', direction_out: 'Outgoing', amount_at_least: 'Amount at least', amount_at_most: 'Amount at most', asset: 'Asset (symbol or contract)',
    label: 'Other address labelled', window: 'Within a time window', new_true: 'New counterparty', new_false: 'Known counterparty'};
  const NEEDS_VALUE = {amount_at_least: 'number', amount_at_most: 'number', asset: 'text', label: 'category'};

  // A window looks at the transfers of the last hours or days (M02-02 to M02-05).
  const MEASURES = {count: 'number of transfers', total: 'sum of one asset', distinct: 'different other addresses', share: 'percent with labelled addresses', top_share: 'percent with one single address'};
  const SPANS = {1: '1 hour', 24: '24 hours', 168: '7 days', 720: '30 days'};
  const newWindow = () => ({measure: 'count', value: '', hours: 24, direction: 'any', asset: '', category: ''});
  const toRow = (c, join) => c.field === 'window' ? {join, kind: 'window', value: '', win: {...newWindow(), ...c, asset: c.asset || '', category: c.category || ''}} : ({join,
    kind: c.field === 'direction' ? 'direction_' + c.value : c.field === 'amount' ? 'amount_' + c.op : c.field === 'new_counterparty' ? 'new_' + c.value : c.field,
    value: ['amount', 'asset', 'label'].includes(c.field) ? c.value : ''});
  const toRows = groups => groups.flatMap((g, i) => g.map((c, j) => toRow(c, i === 0 && j === 0 ? '' : j === 0 ? 'or' : 'and')));
  function toCondition(r) {
    if (r.kind.startsWith('direction_')) return {field: 'direction', value: r.kind.slice(10)};
    if (r.kind.startsWith('amount_')) return {field: 'amount', op: r.kind.slice(7), value: String(r.value).trim()};
    if (r.kind.startsWith('new_')) return {field: 'new_counterparty', value: r.kind === 'new_true'};
    if (r.kind === 'window') {
      const w = r.win, out = {field: 'window', measure: w.measure, hours: Number(w.hours), direction: w.direction, value: String(w.value).trim()};
      if (String(w.asset || '').trim()) out.asset = String(w.asset).trim();
      if (w.measure === 'share') out.category = w.category;
      return out;
    }
    return {field: r.kind, value: String(r.value).trim()};
  }
  function toGroups(rows) {
    const out = [];
    rows.forEach((r, i) => { if (i === 0 || r.join === 'or') out.push([]); out[out.length - 1].push(toCondition(r)); });
    return out;
  }
  const sentence = rows => rows.map((r, i) => (i === 0 ? '' : r.join === 'or' ? ' OR ' : ' AND ') + (r.kind === 'window' ? `at least ${r.win.value || '…'} (${MEASURES[r.win.measure]}${r.win.measure === 'share' ? ' ' + (r.win.category || '…') : ''}${r.win.asset ? ', ' + r.win.asset : ''}${r.win.direction === 'any' ? '' : r.win.direction === 'in' ? ', incoming' : ', outgoing'}) within ${SPANS[r.win.hours] || r.win.hours + ' hours'}` : KINDS[r.kind].toLowerCase()) + (NEEDS_VALUE[r.kind] ? ' ' + (r.value || '…') : '')).join('');

  const options = (all, now) => Object.entries(all).map(([k, v]) => `<option value="${e(k)}"${String(now) === String(k) ? ' selected' : ''}>${e(v)}</option>`).join('');
  function windowFields(w, cats) {
    return `<select class="field" data-w="measure" aria-label="What is counted">${options(MEASURES, w.measure)}</select>` +
      `<input class="field" data-w="value" required inputmode="decimal" maxlength="40" placeholder="At least" aria-label="At least" value="${e(w.value)}" style="width:110px">` +
      `<select class="field" data-w="hours" aria-label="Within">${options(SPANS[w.hours] ? SPANS : {...SPANS, [w.hours]: w.hours + ' hours'}, w.hours)}</select>` +
      `<select class="field" data-w="direction" aria-label="Direction in the window">${options({any: 'In and out', in: 'Incoming', out: 'Outgoing'}, w.direction)}</select>` +
      `<input class="field" data-w="asset" ${w.measure === 'total' ? 'required ' : ''}maxlength="130" placeholder="${w.measure === 'total' ? 'Asset (needed)' : 'Asset (optional)'}" aria-label="Asset in the window" value="${e(w.asset)}" style="width:150px">` +
      (w.measure === 'share' ? `<select class="field" data-w="category" aria-label="Label category in the window">${options(Object.fromEntries(cats.map(c => [c, c.replaceAll('-', ' ')])), w.category)}</select>` : '');
  }
  function valueField(r, cats) {
    if (r.kind === 'window') return windowFields(r.win, cats);
    const need = NEEDS_VALUE[r.kind];
    if (!need) return '';
    if (need === 'category') return `<select class="field" data-c="value" aria-label="Label category">${cats.map(c => `<option value="${e(c)}"${c === r.value ? ' selected' : ''}>${e(c.replaceAll('-', ' '))}</option>`).join('')}</select>`;
    return `<input class="field" data-c="value" required maxlength="130" ${need === 'number' ? 'inputmode="decimal" placeholder="Amount"' : 'placeholder="USDT or 0x…"'} aria-label="Condition value" value="${e(r.value)}" style="width:180px">`;
  }
  function html(state) {
    return `<details${state.rules.length ? ' open' : ''}><summary>Your own rules (${state.rules.length} of ${e(state.max)})</summary>` +
      '<p class="hint">Each rule checks one new transfer. The direction and asset filters above still apply first. A match raises one alert with the severity you choose. A window raises one alert when a transfer carries it over the limit, not one for each transfer after it.</p>' +
      state.rules.map((rule, i) => `<fieldset data-rule="${i}" style="border:1px solid var(--line,#3334);border-radius:8px;padding:8px;margin-top:8px"><legend>Rule ${i + 1}</legend>` +
        `<div class="formrow"><input class="field" data-r="name" required minlength="3" maxlength="80" placeholder="Rule name" aria-label="Rule name" value="${e(rule.name)}" style="flex:1;min-width:200px">` +
        `<select class="field" data-r="severity" aria-label="Severity">${options({medium: 'Medium alert', high: 'High alert'}, rule.severity || 'medium')}</select><label><input type="checkbox" data-r="enabled"${rule.enabled ? ' checked' : ''}> On</label><button class="btn secondary" type="button" data-do="remove-rule">Delete rule</button></div>` +
        rule.rows.map((r, j) => `<div class="formrow" data-row="${j}" style="margin-top:6px">` +
          (j ? `<select class="field" data-c="join" aria-label="Join with the condition above"><option value="and"${r.join === 'and' ? ' selected' : ''}>AND</option><option value="or"${r.join === 'or' ? ' selected' : ''}>OR</option></select>` : '') +
          `<select class="field" data-c="kind" aria-label="Condition">${Object.entries(KINDS).map(([k, v]) => `<option value="${k}"${k === r.kind ? ' selected' : ''}>${v}</option>`).join('')}</select>` + valueField(r, state.cats) +
          (rule.rows.length > 1 ? '<button class="btn secondary" type="button" data-do="remove-row" aria-label="Remove condition">×</button>' : '') + '</div>').join('') +
        `<div class="formrow" style="margin-top:6px"><button class="btn secondary" type="button" data-do="add-row">Add condition</button><span class="hint">Alerts when: ${e(sentence(rule.rows))}</span></div></fieldset>`).join('') +
      `<div class="formrow mt"><input class="field" data-draft="text" maxlength="400" placeholder="Describe a rule in English, for example: more than 5 ETH goes to an exchange" aria-label="Describe a rule in English" value="${e(state.draftText || '')}" style="flex:1;min-width:220px"><button class="btn secondary" type="button" data-do="draft"${state.rules.length < state.max ? '' : ' disabled'}>Write a draft</button></div>` +
      `<div data-draft="result" aria-live="polite">${state.draft ? draftHtml(state.draft) : ''}</div>` + (state.preview ? previewHtml(state.preview) : '') +
      `<div class="formrow mt">${state.rules.length < state.max ? '<button class="btn secondary" type="button" data-do="add-rule">Add rule</button>' : ''}<button class="btn secondary" type="button" data-do="preview">Try on stored transfers</button><button class="btn" type="button" data-do="save">Save your rules</button><span class="hint" role="status">${e(state.message || '')}</span></div></details>`;
  }

  // M02-10: what the rules would have raised. Nothing is saved.
  function previewHtml(p) {
    return `<div class="message" role="status"><b>On ${e(p.transfers)} stored transfer(s)${p.from ? ` from ${e(p.from.slice(0, 16).replace('T', ' '))} to ${e(p.to.slice(0, 16).replace('T', ' '))} UTC` : ''}, these rules raise ${e(p.alerts)} alert(s).</b><ul>` +
      p.rules.map(r => `<li>${e(r.name)}${r.enabled ? '' : ' (switched off)'}: ${e(r.alerts)}${r.transactions.length ? `. <span class="mono">${r.transactions.slice(0, 3).map(e).join(', ')}</span>${r.alerts > 3 ? ' and more' : ''}` : ''}</li>`).join('') + `</ul><p class="hint">${e(p.note)}</p></div>`;
  }

  // S9.5.02: what a sentence became. Used by the wallet rules and by the organisation risk rules.
  function draftHtml(d) {
    const missed = d.not_understood.length ? `<div class="message error"><b>${d.rule ? 'These parts are not in the rule, so it matches more or other transfers than your sentence:' : 'Not used:'}</b><ul>${d.not_understood.map(m => `<li>"${e(m.text)}": ${e(m.why)}</li>`).join('')}</ul></div>` : '';
    return (d.fields.length ? '<div class="tablewrap"><table><thead><tr><th scope="col">Field</th><th scope="col">Value</th><th scope="col">From your words</th></tr></thead><tbody>' +
        d.fields.map(f => `<tr><td>${e(f.field)}</td><td>${e(f.value === true ? 'yes' : f.value === false ? 'no' : f.value === 'in' ? 'incoming' : f.value === 'out' ? 'outgoing' : f.value)}</td><td>${e(f.from)}</td></tr>`).join('') + '</tbody></table></div>' : '') +
      missed + d.notes.map(n => `<p class="hint">${e(n)}</p>`).join('') + (d.missing.length ? `<p><b>Still to choose: ${e(d.missing.join(', '))}.</b></p>` : '') +
      (d.rule ? '<p><b>The draft is in the form. Check it, then save it yourself.</b></p>' : '<p><b>No draft was made.</b></p>') + `<p class="hint">${e(d.note)}</p>`;
  }

  let current = null;
  async function open(watchId, box) {
    if (!box) return;
    const state = {rules: [], cats: [], max: 10, message: ''};
    current = state;
    box.innerHTML = '';
    const url = `/api/v1/monitoring/watches/${encodeURIComponent(watchId)}/custom-rules`;
    const draw = () => { box.innerHTML = html(state); const d = box.querySelector('details'); if (d) d.open = true; };
    const fromServer = d => { state.rules = d.rules.map(r => ({name: r.name, enabled: r.enabled, severity: r.severity || 'medium', rows: toRows(r.groups)})); };
    try {
      const d = await api(url);
      if (current !== state) return;            // another wallet was opened meanwhile
      state.cats = d.categories; state.max = d.max_rules; fromServer(d);
      box.innerHTML = html(state);
    } catch (err) { box.innerHTML = `<p class="hint">Your own rules could not be loaded: ${e(err.message)}</p>`; return; }
    const at = node => { const f = node.closest('[data-rule]'), row = node.closest('[data-row]'); const rule = f && state.rules[f.dataset.rule]; return {rule, i: f && +f.dataset.rule, row: row && rule.rows[row.dataset.row], j: row && +row.dataset.row}; };
    box.oninput = ev => {
      if (ev.target.dataset.draft === 'text') { state.draftText = ev.target.value; return; }
      const {rule, row} = at(ev.target), r = ev.target.dataset.r, c = ev.target.dataset.c;
      if (r === 'name') rule.name = ev.target.value;
      if (r === 'enabled') rule.enabled = ev.target.checked;
      if (c === 'value') row.value = ev.target.value;
      if (ev.target.dataset.w && ev.target.tagName !== 'SELECT') row.win[ev.target.dataset.w] = ev.target.value;
    };
    box.onchange = ev => {
      if (ev.target.dataset.draft) return;
      const {row, rule} = at(ev.target), c = ev.target.dataset.c, w = ev.target.dataset.w;
      if (ev.target.dataset.r === 'severity') rule.severity = ev.target.value;
      if (w && ev.target.tagName === 'SELECT') { row.win[w] = ev.target.value; if (w === 'measure' && ev.target.value === 'share' && !row.win.category) row.win.category = state.cats[0]; draw(); }
      if (c === 'join') row.join = ev.target.value;
      if (c === 'kind') { row.kind = ev.target.value; row.value = row.kind === 'label' ? state.cats[0] : ''; if (row.kind === 'window') row.win = newWindow(); }
      if (c) draw();
    };
    box.onclick = async ev => {
      const b = ev.target.closest('[data-do]');
      if (!b) return;
      const {rule, i, j} = at(b);
      state.message = '';
      if (b.dataset.do === 'add-rule') state.rules.push({name: '', enabled: true, rows: [{join: '', kind: 'amount_at_least', value: ''}]});
      if (b.dataset.do === 'remove-rule') state.rules.splice(i, 1);
      if (b.dataset.do === 'add-row') rule.rows.push({join: 'and', kind: 'direction_out', value: ''});
      if (b.dataset.do === 'remove-row') { rule.rows.splice(j, 1); rule.rows[0].join = ''; }
      if (b.dataset.do === 'draft') {
        b.disabled = true;
        try {
          state.draft = await api('/api/v1/rule-drafts', {method: 'POST', body: JSON.stringify({kind: 'watch', text: state.draftText || ''})});
          if (state.draft.rule) state.rules.push({name: state.draft.rule.name, enabled: true, rows: toRows(state.draft.rule.groups)});
        } catch (err) { state.draft = null; state.message = err.message; }
        if (current !== state) return;
      }
      const rules = () => state.rules.map(r => ({name: r.name, enabled: r.enabled, severity: r.severity || 'medium', groups: toGroups(r.rows)}));
      state.preview = null;
      if (b.dataset.do === 'preview') {
        b.disabled = true;
        try { state.preview = await api(url + '/preview', {method: 'POST', body: JSON.stringify({rules: rules()})}); }
        catch (err) { state.message = err.message; }
        if (current !== state) return;
      }
      if (b.dataset.do === 'save') {
        state.draft = null;
        b.disabled = true;
        try { fromServer(await api(url, {method: 'PUT', body: JSON.stringify({rules: rules()})})); state.message = 'Saved.'; }
        catch (err) { state.message = err.message; }
        if (current !== state) return;
      }
      draw();
    };
  }
  globalThis.customRulesUi = {open, toRows, toGroups, sentence, html, draftHtml, previewHtml};
}());
