// AMLPro S6.16.03: customer-specific monitoring limits. On the Customers page they are edited; on the Watchlist page each
// setting shows the value that applies and whether it comes from the wallet's own rule, a customer or the default.
'use strict';
(function () {
  const e = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const el = id => document.getElementById(id);
  const CONTROLS = {large_threshold: 'mrThreshold', alert_new_counterparty: 'mrNewCp', alert_activity: 'mrActivity',
    alert_destinations: 'mrDestinations', alert_flagged_hop: 'mrFlaggedHop'};
  const DEFAULTS = {large_threshold: '', alert_new_counterparty: true, alert_activity: false, alert_destinations: true, alert_flagged_hop: false};
  let state = null, wanted = null;

  const shown = x => x.field === 'large_threshold' ? (x.value ? 'at ' + x.value : 'no amount set') : x.value ? 'on' : 'off';
  function from(x) {
    if (x.source === 'customer') return `customer ${e(x.customer)}, limits version ${Number(x.version)}`;
    if (x.source === 'default') return 'default';
    return "this wallet's own rule" + (x.not_used ? ' (a customer limit exists and is not used)' : '');
  }
  function watchHtml(s) {
    const lines = s.lines.map(x => {
      const own = s.own.has(x.field), was = x.source === 'wallet';
      const text = own === was ? `<b>${e(shown(x))}</b> · from ${from(x)}` : own ? "changed here; becomes this wallet's own rule when you save" : "the customer's limit or the default, after you save";
      return `<li style="margin:4px 0">${e(x.label)}: ${text}` + (own ? ` <button class="btn secondary" type="button" data-limit-release="${e(x.field)}" aria-label="Stop using the wallet's own rule for ${e(x.label)}">Use customer limit or default</button>` : '') + '</li>';
    }).join('');
    return `<h3 style="font-size:15px;margin:0">Limits that apply to this wallet</h3><ul style="margin:4px 0 0;padding-left:18px;overflow-wrap:anywhere">${lines}</ul><p class="hint">${e(s.note)}</p>`;
  }
  const draw = () => { const box = el('monLimits'); if (box) box.innerHTML = state ? watchHtml(state) : ''; };
  function put(field, value) {
    const c = el(CONTROLS[field]);
    if (c) { if (field === 'large_threshold') c.value = value || ''; else c.checked = !!value; }
  }
  // Settings the wallet does not have of its own show the value that applies, so the form never contradicts the monitor.
  function openRules(r) {
    state = {own: new Set(r.own_fields || []), lines: r.limits || [], note: r.limits_note || ''};
    for (const x of state.lines) if (x.field !== 'large_threshold' || x.source === 'wallet') put(x.field, x.value);
    draw();
  }
  const inherit = () => state ? Object.keys(CONTROLS).filter(f => !state.own.has(f)) : [];
  function own(field) { if (state && CONTROLS[field]) { state.own.add(field); draw(); } }
  function release(field) { if (state) { state.own.delete(field); put(field, DEFAULTS[field]); draw(); } }

  function parseAmounts(text) {
    const out = {};
    for (const line of String(text).split('\n').map(x => x.trim()).filter(Boolean)) {
      const m = line.match(/^(\S+)\s+(\S+)$/);
      if (!m) throw new Error(`Write one asset and one amount per line, for example "USDT 10000". Check: ${line}`);
      if (Object.hasOwn(out, m[1])) throw new Error(`${m[1]} is listed twice`);
      out[m[1]] = m[2];
    }
    return out;
  }
  const amountsText = a => Object.entries(a || {}).map(([k, v]) => `${k} ${v}`).join('\n');
  function customerHtml(d) {
    const l = d.limits, types = d.alert_types || [], name = f => (types.find(t => t.field === f) || {}).label || f;
    const summary = x => [...Object.entries(x.large_amounts).map(([k, v]) => `${k} at ${v}`), ...Object.entries(x.alerts).map(([k, v]) => `${name(k)} ${v ? 'on' : 'off'}`)].join('; ') || 'no limits';
    const watches = (d.your_watches || []).map(w => `<li>${e(w.network)} <span class="mono" style="overflow-wrap:anywhere">${e(w.address)}</span>` +
      (w.own.length ? `: the wallet's own rule wins for ${e(w.own.map(f => f === 'large_threshold' ? 'large transfers' : name(f).toLowerCase()).join(', '))}` : ': uses these limits') + '</li>').join('');
    const form = d.can_edit ? '<form id="cuLimitsForm" class="grid" style="gap:8px" autocomplete="off">' +
      `<label>Large-transfer amount per asset, one per line (at most ${Number(d.max_assets)})<textarea class="field" id="cuLimAmounts" rows="3" placeholder="USDT 10000&#10;BTC 0.5" style="width:100%">${e(amountsText(l.large_amounts))}</textarea></label>` +
      '<div class="formrow">' + types.map(t => `<label class="hint">${e(t.label)} <select class="field" data-limit-alert="${e(t.field)}">` +
        [['', `Default (${t.default ? 'on' : 'off'})`], ['on', 'On'], ['off', 'Off']].map(([v, text]) => `<option value="${v}"${v === (t.field in l.alerts ? (l.alerts[t.field] ? 'on' : 'off') : '') ? ' selected' : ''}>${text}</option>`).join('') + '</select></label>').join('') + '</div>' +
      '<div class="formrow"><input class="field" id="cuLimWhy" minlength="5" maxlength="500" required placeholder="Reason for this change (required)" aria-label="Reason for the limit change" style="flex:1;min-width:200px"><button class="btn secondary" type="submit">Save monitoring limits</button></div></form>'
      : '<p class="hint">Only the customer\'s creator or the Super Admin can change these limits.</p>';
    return `<h3>Monitoring limits</h3><p>${l.version ? `<span class="badge">Version ${Number(l.version)}</span> ${e(summary(l))}` : '<span class="badge">None set</span> Watched wallets use their own rule or the default.'}</p>` + form +
      (watches ? `<p class="hint">Your watched wallets on this customer:</p><ul>${watches}</ul>` : '<p class="hint">You watch none of this customer\'s addresses.</p>') +
      ((d.history || []).length ? '<details><summary class="hint">Version history</summary><ul>' + d.history.map(h => `<li>v${Number(h.version)}: ${e(summary(h))}. ${e(h.rationale)} <span class="hint">(${e(h.updated_by)}, ${e(String(h.updated_at).slice(0, 16).replace('T', ' '))})</span></li>`).join('') + '</ul></details>' : '') +
      `<p class="hint">${e(d.note)}</p><div class="message hidden" id="cuLimMsg" role="status"></div>`;
  }
  const url = id => `/api/v1/customers/${encodeURIComponent(id)}/monitoring-limits`;
  function say(text, kind) { const m = el('cuLimMsg'); if (m) { m.textContent = text; m.className = 'message ' + kind; } }
  async function openCustomer(id) {
    const box = el('cuLimits');
    if (!box) return;
    wanted = id; box.innerHTML = '';
    try { const d = await api(url(id)); if (wanted === id) box.innerHTML = customerHtml(d); }
    catch (err) { if (wanted === id) box.innerHTML = `<div class="message error">The monitoring limits could not be loaded, so do not read this as none set. ${e(err.message)}</div>`; }
  }
  async function saveCustomer(form) {
    const id = wanted;
    try {
      const alerts = {};
      form.querySelectorAll('[data-limit-alert]').forEach(s => { if (s.value) alerts[s.dataset.limitAlert] = s.value === 'on'; });
      const d = await api(url(id), {method: 'PUT', body: JSON.stringify({large_amounts: parseAmounts(el('cuLimAmounts').value), alerts, rationale: el('cuLimWhy').value.trim()})});
      if (wanted === id) { el('cuLimits').innerHTML = customerHtml(d); say('Saved as a new version. It applies from the next check.', 'success'); }
    } catch (err) { say(err.message, 'error'); }
  }

  if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', () => {
    for (const [field, id] of Object.entries(CONTROLS)) el(id)?.addEventListener('input', () => own(field));
    el('monLimits')?.addEventListener('click', ev => { const b = ev.target.closest('[data-limit-release]'); if (b) release(b.dataset.limitRelease); });
    el('cuLimits')?.addEventListener('submit', ev => { if (ev.target.id === 'cuLimitsForm') { ev.preventDefault(); saveCustomer(ev.target); } });
  });
  globalThis.customerLimitsUi = {openRules, inherit, own, release, watchHtml, customerHtml, parseAmounts, openCustomer};
})();
