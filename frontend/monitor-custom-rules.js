(function () {
  'use strict';
  // Rule builder for one watched wallet (S6.16). Conditions read top to bottom: AND joins, OR starts a new group.
  const e = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const KINDS = {direction_in: 'Incoming', direction_out: 'Outgoing', amount_at_least: 'Amount at least', amount_at_most: 'Amount at most', asset: 'Asset (symbol or contract)',
    label: 'Other address labelled', new_true: 'New counterparty', new_false: 'Known counterparty'};
  const NEEDS_VALUE = {amount_at_least: 'number', amount_at_most: 'number', asset: 'text', label: 'category'};

  const toRow = (c, join) => ({join,
    kind: c.field === 'direction' ? 'direction_' + c.value : c.field === 'amount' ? 'amount_' + c.op : c.field === 'new_counterparty' ? 'new_' + c.value : c.field,
    value: ['amount', 'asset', 'label'].includes(c.field) ? c.value : ''});
  const toRows = groups => groups.flatMap((g, i) => g.map((c, j) => toRow(c, i === 0 && j === 0 ? '' : j === 0 ? 'or' : 'and')));
  function toCondition(r) {
    if (r.kind.startsWith('direction_')) return {field: 'direction', value: r.kind.slice(10)};
    if (r.kind.startsWith('amount_')) return {field: 'amount', op: r.kind.slice(7), value: String(r.value).trim()};
    if (r.kind.startsWith('new_')) return {field: 'new_counterparty', value: r.kind === 'new_true'};
    return {field: r.kind, value: String(r.value).trim()};
  }
  function toGroups(rows) {
    const out = [];
    rows.forEach((r, i) => { if (i === 0 || r.join === 'or') out.push([]); out[out.length - 1].push(toCondition(r)); });
    return out;
  }
  const sentence = rows => rows.map((r, i) => (i === 0 ? '' : r.join === 'or' ? ' OR ' : ' AND ') + KINDS[r.kind].toLowerCase() + (NEEDS_VALUE[r.kind] ? ' ' + (r.value || '…') : '')).join('');

  function valueField(r, cats) {
    const need = NEEDS_VALUE[r.kind];
    if (!need) return '';
    if (need === 'category') return `<select class="field" data-c="value" aria-label="Label category">${cats.map(c => `<option value="${e(c)}"${c === r.value ? ' selected' : ''}>${e(c.replaceAll('-', ' '))}</option>`).join('')}</select>`;
    return `<input class="field" data-c="value" required maxlength="130" ${need === 'number' ? 'inputmode="decimal" placeholder="Amount"' : 'placeholder="USDT or 0x…"'} aria-label="Condition value" value="${e(r.value)}" style="width:180px">`;
  }
  function html(state) {
    return `<details${state.rules.length ? ' open' : ''}><summary>Your own rules (${state.rules.length} of ${e(state.max)})</summary>` +
      '<p class="hint">Each rule checks one new transfer. The direction and asset filters above still apply first. A match raises one medium alert.</p>' +
      state.rules.map((rule, i) => `<fieldset data-rule="${i}" style="border:1px solid var(--line,#3334);border-radius:8px;padding:8px;margin-top:8px"><legend>Rule ${i + 1}</legend>` +
        `<div class="formrow"><input class="field" data-r="name" required minlength="3" maxlength="80" placeholder="Rule name" aria-label="Rule name" value="${e(rule.name)}" style="flex:1;min-width:200px">` +
        `<label><input type="checkbox" data-r="enabled"${rule.enabled ? ' checked' : ''}> On</label><button class="btn secondary" type="button" data-do="remove-rule">Delete rule</button></div>` +
        rule.rows.map((r, j) => `<div class="formrow" data-row="${j}" style="margin-top:6px">` +
          (j ? `<select class="field" data-c="join" aria-label="Join with the condition above"><option value="and"${r.join === 'and' ? ' selected' : ''}>AND</option><option value="or"${r.join === 'or' ? ' selected' : ''}>OR</option></select>` : '') +
          `<select class="field" data-c="kind" aria-label="Condition">${Object.entries(KINDS).map(([k, v]) => `<option value="${k}"${k === r.kind ? ' selected' : ''}>${v}</option>`).join('')}</select>` + valueField(r, state.cats) +
          (rule.rows.length > 1 ? '<button class="btn secondary" type="button" data-do="remove-row" aria-label="Remove condition">×</button>' : '') + '</div>').join('') +
        `<div class="formrow" style="margin-top:6px"><button class="btn secondary" type="button" data-do="add-row">Add condition</button><span class="hint">Alerts when: ${e(sentence(rule.rows))}</span></div></fieldset>`).join('') +
      `<div class="formrow mt">${state.rules.length < state.max ? '<button class="btn secondary" type="button" data-do="add-rule">Add rule</button>' : ''}<button class="btn" type="button" data-do="save">Save your rules</button><span class="hint" role="status">${e(state.message || '')}</span></div></details>`;
  }

  let current = null;
  async function open(watchId, box) {
    if (!box) return;
    const state = {rules: [], cats: [], max: 10, message: ''};
    current = state;
    box.innerHTML = '';
    const url = `/api/v1/monitoring/watches/${encodeURIComponent(watchId)}/custom-rules`;
    const draw = () => { box.innerHTML = html(state); const d = box.querySelector('details'); if (d) d.open = true; };
    const fromServer = d => { state.rules = d.rules.map(r => ({name: r.name, enabled: r.enabled, rows: toRows(r.groups)})); };
    try {
      const d = await api(url);
      if (current !== state) return;            // another wallet was opened meanwhile
      state.cats = d.categories; state.max = d.max_rules; fromServer(d);
      box.innerHTML = html(state);
    } catch (err) { box.innerHTML = `<p class="hint">Your own rules could not be loaded: ${e(err.message)}</p>`; return; }
    const at = node => { const f = node.closest('[data-rule]'), row = node.closest('[data-row]'); const rule = f && state.rules[f.dataset.rule]; return {rule, i: f && +f.dataset.rule, row: row && rule.rows[row.dataset.row], j: row && +row.dataset.row}; };
    box.oninput = ev => {
      const {rule, row} = at(ev.target), r = ev.target.dataset.r, c = ev.target.dataset.c;
      if (r === 'name') rule.name = ev.target.value;
      if (r === 'enabled') rule.enabled = ev.target.checked;
      if (c === 'value') row.value = ev.target.value;
    };
    box.onchange = ev => {
      const {row} = at(ev.target), c = ev.target.dataset.c;
      if (c === 'join') row.join = ev.target.value;
      if (c === 'kind') { row.kind = ev.target.value; row.value = row.kind === 'label' ? state.cats[0] : ''; }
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
      if (b.dataset.do === 'save') {
        b.disabled = true;
        try { fromServer(await api(url, {method: 'PUT', body: JSON.stringify({rules: state.rules.map(r => ({name: r.name, enabled: r.enabled, groups: toGroups(r.rows)}))})})); state.message = 'Saved.'; }
        catch (err) { state.message = err.message; }
        if (current !== state) return;
      }
      draw();
    };
  }
  globalThis.customRulesUi = {open, toRows, toGroups, sentence, html};
}());
