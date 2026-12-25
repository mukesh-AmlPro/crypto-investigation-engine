// AMLPro: customer profiles (Workspace → Customers). Group addresses, screen them together, show the worst result
// and the consolidated risk across saved address, deposit and withdrawal screenings and decisions (S7.21.11), with a
// customer-specific risk policy that can only add attention (S7.21.10).
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const RISKY = ['Official Sanctions Match', 'Verified Illicit Attribution', 'High-Risk Exposure'];
  let current = null, armed = false, networksLoaded = false;

  function badge(status) {
    if (!status) return '<span class="badge">Not screened</span>';
    const cls = RISKY.includes(status) ? 'b-bad' : status === 'Suspicious / Under Review' ? 'b-warn' : status === 'No Direct Match Found' ? 'b-ok' : '';
    return `<span class="badge ${cls}">${e(status)}</span>`;
  }

  function listHtml(items) {
    if (!items.length) return '<p class="hint">No customers yet. Create one above, then add its addresses.</p>';
    return '<div class="tablewrap"><table><thead><tr><th>Customer</th><th>Reference</th><th>Addresses</th><th>Networks</th><th>Overall result</th></tr></thead><tbody>' +
      items.map(c => `<tr class="cu-row" data-cu="${e(c.id)}" tabindex="0" style="cursor:pointer"><td><b>${e(c.name)}</b><br><span class="hint">${e(c.id)}</span></td>` +
        `<td>${e(c.reference || '—')}</td><td>${Number(c.address_count)}${c.unscreened ? ` <span class="hint">(${Number(c.unscreened)} not screened)</span>` : ''}</td>` +
        `<td>${e((c.networks || []).join(', ') || '—')}</td><td>${badge(c.overall_status)}</td></tr>`).join('') + '</tbody></table></div>';
  }

  function tilesHtml(p) {
    const tiles = [['Overall result', badge(p.overall_status)], ['Addresses', String(p.addresses.length)],
      ['Networks', e(p.networks.join(', ') || '—')], ['Not screened', String(p.unscreened)]];
    return tiles.map(([k, v]) => `<div class="an-tile"><span>${e(k)}</span><b style="font-size:16px">${v}</b></div>`).join('');
  }

  function addrsHtml(p) {
    if (!p.addresses.length) return '<p class="hint">No addresses yet.</p>';
    const net = a => (typeof addrLink === 'function' ? addrLink(a.network, a.address, a.address) : e(a.address));
    return '<div class="tablewrap"><table><thead><tr><th>Network</th><th>Address</th><th>Label</th><th>Latest result</th><th>Screened</th>' +
      (p.can_edit ? '<th></th>' : '') + '</tr></thead><tbody>' + p.addresses.map(a => `<tr><td>${e(a.network)}</td><td class="mono">${net(a)}</td>` +
        `<td>${e(a.label || '—')}</td><td>${badge(a.last_status)}${a.last_reasons ? `<br><span class="hint">${e(a.last_reasons)}</span>` : ''}</td>` +
        `<td><span class="hint">${e(a.last_screened_at ? String(a.last_screened_at).slice(0, 16).replace('T', ' ') : '—')}</span></td>` +
        (p.can_edit ? `<td><button class="btn secondary sm" type="button" data-cu-rm="${e(a.id)}">Remove</button></td>` : '') + '</tr>').join('') + '</tbody></table></div>';
  }

  const GAP = {not_screened: 'not screened', transactions_not_read: 'transactions not read', out_of_date: 'out of date'};
  const KIND = {address: 'Address', deposit: 'Deposit', withdrawal: 'Withdrawal'};

  function riskHtml(r) {
    if (!r || !r.coverage) return '';
    const c = r.coverage, d = r.decisions || {};
    const cov = `${Number(c.screened)} of ${Number(c.addresses)} screened` + (c.complete ? ' · complete' :
      ` · ${Number(c.not_screened)} not screened, ${Number(c.transactions_not_read)} incomplete, ${Number(c.out_of_date)} older than ${Number(c.stale_after_days)} days`);
    const drivers = (r.drivers || []).map(x => `<li>${e(KIND[x.kind] || x.kind)} <span class="mono">${e(x.network)}:${e(x.address)}</span> ` +
      `${badge(x.status)}${(x.gaps || []).length ? ` <span class="hint">(${e(x.gaps.map(g => GAP[g] || g).join(', '))})</span>` : ''}` +
      `${(x.reasons || []).length ? `<br><span class="hint">${e(x.reasons.join(' '))}</span>` : ''}</li>`).join('');
    const transfers = (r.transfers || []).map(t => `<tr><td>${e(KIND[t.kind] || t.kind)}</td><td class="mono">${e(t.network)}:${e(t.address)}</td>` +
      `<td>${badge(t.status)}</td><td>${t.review_required ? 'Review asked' : 'No review asked (not clearance)'}</td>` +
      `<td>${t.decision ? e(t.decision.decision_label) + ` <span class="hint">(${e(String(t.decision.state).replace(/_/g, ' '))})</span>` : '<span class="hint">No decision</span>'}</td></tr>`).join('');
    return `<h3>Consolidated risk</h3><div class="an-tiles">` +
      `<div class="an-tile"><span>Consolidated result</span><b style="font-size:16px">${r.consolidated_result ? badge(r.consolidated_result) : '<span class="badge">No addresses</span>'}</b></div>` +
      `<div class="an-tile"><span>Coverage</span><b style="font-size:14px">${e(cov)}</b></div>` +
      (r.policy_outcome ? `<div class="an-tile"><span>Policy${r.policy && !r.policy.is_default ? ` v${Number(r.policy.version)}` : ' (default)'}</span>` +
        `<b style="font-size:14px">${badgeAction(r.policy_outcome.action)}</b><span class="hint">${e(r.policy_outcome.why)}</span></div>` : '') +
      `<div class="an-tile"><span>Decisions</span><b style="font-size:14px">${Number(d.total || 0)} recorded · ${Number(d.awaiting_approval || 0)} awaiting approval · ${Number(d.open || 0)} on hold or escalated</b></div></div>` +
      ((r.needs_attention || []).length ? `<div class="message error">${r.needs_attention.map(e).join('<br>')}</div>` : '') +
      (drivers ? `<p><b>Why:</b></p><ul>${drivers}</ul>` : '') +
      (transfers ? '<div class="tablewrap"><table><thead><tr><th>Latest transfer screening</th><th>Address</th><th>Result</th><th>Review</th><th>Decision</th></tr></thead><tbody>' + transfers + '</tbody></table></div>' : '') +
      `<p class="hint">${e(r.rule)} ${e(r.note)}</p>`;
  }

  const ACTION = {hold: ['b-bad', 'Hold for review'], review: ['b-warn', 'Review'], none: ['', 'No action required (not clearance)']};
  function badgeAction(a) { const [cls, text] = ACTION[a] || ['', String(a || '')]; return `<span class="badge ${cls}">${e(text)}</span>`; }

  function policyHtml(d) {
    if (!d || !d.policy) return '';
    const p = d.policy, o = d.options || {};
    const summary = `Re-screen every ${Number(p.rescreen_days)} day(s) · hold from <b>${e(p.hold_from)}</b> · unfinished checks: ${e(p.insufficient_action)}`;
    const head = `<h3>Customer risk policy</h3><p>${p.is_default ? '<span class="badge">Default</span> ' : `<span class="badge">Version ${Number(p.version)}</span> `}${summary}` +
      (p.is_default ? '' : `<br><span class="hint">${e(p.rationale)} — ${e(p.updated_by)}, ${e(String(p.updated_at || '').slice(0, 16).replace('T', ' '))}</span>`) + '</p>';
    const opt = (list, cur) => (list || []).map(v => `<option value="${e(v)}"${v === cur ? ' selected' : ''}>${e(v)}</option>`).join('');
    const days = o.rescreen_days || {min: 1, max: 30};
    const form = d.can_edit ? `<form id="cuPolicyForm" class="formrow" autocomplete="off">` +
      `<label class="hint">Re-screen within (days) <input class="field" id="cuPolDays" type="number" min="${Number(days.min)}" max="${Number(days.max)}" value="${Number(p.rescreen_days)}" required style="width:90px"></label>` +
      `<label class="hint">Hold from <select class="field" id="cuPolHold">${opt(o.hold_from, p.hold_from)}</select></label>` +
      `<label class="hint">Unfinished checks <select class="field" id="cuPolInsuff">${opt(o.insufficient_action, p.insufficient_action)}</select></label>` +
      `<input class="field" id="cuPolWhy" minlength="5" maxlength="500" placeholder="Reason for this change (required)" aria-label="Reason for the policy change" required style="flex:1;min-width:220px">` +
      `<button class="btn secondary" type="submit">Save policy version</button></form>` : '<p class="hint">Only the customer\'s creator or the Super Admin can change this policy.</p>';
    const hist = (d.history || []).length ? '<details><summary class="hint">Version history</summary><ul>' + d.history.map(h =>
      `<li>v${Number(h.version)}: ${Number(h.rescreen_days)} day(s), hold from ${e(h.hold_from)}, unfinished: ${e(h.insufficient_action)} — ${e(h.rationale)} <span class="hint">(${e(h.updated_by)}, ${e(String(h.updated_at || '').slice(0, 16).replace('T', ' '))})</span></li>`).join('') + '</ul></details>' : '';
    return head + form + hist + `<p class="hint">${e(d.note)}</p>`;
  }

  async function loadPolicy(id) {
    const box = el('cuPolicy'); if (!box) return;
    try { const d = await api(`/api/v1/customers/${encodeURIComponent(id)}/policy`); if (current && current.id === id) box.innerHTML = policyHtml(d); }
    catch (err) { box.innerHTML = `<div class="message error">This part could not be loaded, so do not read it as empty. ${e(err.message)}</div>`; }
  }

  async function loadRisk(id) {
    const box = el('cuRisk'); if (!box) return;
    box.innerHTML = globalThis.loadingHtml?.('the consolidated risk') ?? '<p class=\"hint\">Loading…</p>';
    try { const r = await api(`/api/v1/customers/${encodeURIComponent(id)}/risk`); if (current && current.id === id) box.innerHTML = riskHtml(r); }
    catch (err) { box.innerHTML = `<div class="message error">This part could not be loaded, so do not read it as empty. ${e(err.message)}</div>`; }
  }

  function show(text, kind) { const m = el('cuMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  function renderDetail(p) {
    current = p; armed = false;
    el('cuDetail').classList.remove('hidden');
    el('cuTitle').textContent = p.name;
    el('cuSub').textContent = `${p.id}${p.reference ? ' · ' + p.reference : ''} · created by ${p.created_by}`;
    el('cuTiles').innerHTML = tilesHtml(p);
    el('cuAddrs').innerHTML = addrsHtml(p);
    el('cuAddrForm').classList.toggle('hidden', !p.can_edit);
    el('cuDelete').classList.toggle('hidden', !p.can_edit);
    el('cuDelete').textContent = 'Delete customer';
    loadRisk(p.id);
    loadPolicy(p.id);
    globalThis.customerLimitsUi?.openCustomer(p.id);
  }

  async function loadList() {
    try { el('cuList').innerHTML = listHtml((await api('/api/v1/customers')).items || []); }
    catch (err) { el('cuList').innerHTML = `<div class="message error">Your customers could not be loaded, so do not read this as an empty list. ${e(err.message)}</div>`; }
  }

  async function open(id) {
    try { renderDetail(await api(`/api/v1/customers/${encodeURIComponent(id)}`)); el('cuDetail').scrollIntoView({behavior: globalThis.amlproScrollBehavior?.() || 'auto'}); }
    catch (err) { show(err.message, 'error'); }
  }

  async function loadNetworks() {
    if (networksLoaded) return;
    try {
      const d = await api('/api/v1/chains');
      el('cuNet').innerHTML = (d.networks || []).map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join('');
      networksLoaded = true;
    } catch (err) { /* the add form shows an error on submit */ }
  }

  async function act(fn) { try { await fn(); } catch (err) { show(err.message, 'error'); } }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('cuForm')) return;
    el('cuForm').addEventListener('submit', ev => { ev.preventDefault(); act(async () => {
      const p = await api('/api/v1/customers', {method: 'POST', body: JSON.stringify({name: el('cuName').value.trim(), reference: el('cuRef').value.trim()})});
      el('cuName').value = ''; el('cuRef').value = ''; show('Customer created. Add its addresses below.', 'success');
      loadList(); open(p.id);
    }); });
    el('cuList').addEventListener('click', ev => { const r = ev.target.closest('[data-cu]'); if (r) open(r.dataset.cu); });
    el('cuList').addEventListener('keydown', ev => { const r = ev.target.closest('[data-cu]'); if (r && ev.key === 'Enter') open(r.dataset.cu); });
    el('cuAddrForm').addEventListener('submit', ev => { ev.preventDefault(); act(async () => {
      const p = await api(`/api/v1/customers/${encodeURIComponent(current.id)}/addresses`, {method: 'POST',
        body: JSON.stringify({network: el('cuNet').value, address: el('cuAddr').value.trim(), label: el('cuLabel').value.trim()})});
      el('cuAddr').value = ''; el('cuLabel').value = '';
      renderDetail({...p, can_edit: current.can_edit}); loadList();
    }); });
    el('cuAddrs').addEventListener('click', ev => { const b = ev.target.closest('[data-cu-rm]'); if (b) act(async () => {
      const p = await api(`/api/v1/customers/${encodeURIComponent(current.id)}/addresses/${encodeURIComponent(b.dataset.cuRm)}`, {method: 'DELETE'});
      renderDetail({...p, can_edit: current.can_edit}); loadList();
    }); });
    const pol = el('cuPolicy');
    if (pol) pol.addEventListener('submit', ev => { if (ev.target.id !== 'cuPolicyForm') return; ev.preventDefault(); act(async () => {
      await api(`/api/v1/customers/${encodeURIComponent(current.id)}/policy`, {method: 'PUT', body: JSON.stringify({
        rescreen_days: Number(el('cuPolDays').value), hold_from: el('cuPolHold').value,
        insufficient_action: el('cuPolInsuff').value, rationale: el('cuPolWhy').value.trim()})});
      show('Customer policy saved as a new version.', 'success'); loadPolicy(current.id); loadRisk(current.id);
    }); });
    el('cuScreen').addEventListener('click', () => act(async () => {
      const b = el('cuScreen'); b.disabled = true; b.textContent = 'Screening…';
      try {
        const p = await api(`/api/v1/customers/${encodeURIComponent(current.id)}/screen`, {method: 'POST'});
        renderDetail({...p, can_edit: current.can_edit}); loadList();
        show((p.errors || []).length ? `Screened with ${p.errors.length} network error(s): ${p.errors.map(x => x.network + ': ' + x.error).join('; ')}` : 'All addresses screened.',
          (p.errors || []).length ? 'error' : 'success');
      } finally { b.disabled = false; b.textContent = 'Screen all addresses'; }
    }));
    el('cuDelete').addEventListener('click', () => act(async () => {
      if (!armed) { armed = true; el('cuDelete').textContent = 'Click again to delete'; return; }
      await api(`/api/v1/customers/${encodeURIComponent(current.id)}`, {method: 'DELETE'});
      el('cuDetail').classList.add('hidden'); current = null; show('Customer deleted.', 'success'); loadList();
    }));
    const onPage = () => { if ((location.hash || '').slice(1) === 'customers' && typeof signedInUser !== 'undefined' && signedInUser) { loadList(); loadNetworks(); } };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.customersUx = {listHtml, addrsHtml, tilesHtml, badge, riskHtml, policyHtml, badgeAction};
}());
