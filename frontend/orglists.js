// AMLPro: organisation blacklist / whitelist (Address labels page). Super Admins edit; everyone reads.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  let armed = null, canEdit = false, timer = null;

  function rowsHtml(d) {
    canEdit = !!d.can_edit;
    const review = (d.to_review || []).length ? `<div class="message" role="status"><b>Whitelist entries to review (${d.to_review.length})</b><ul>${d.to_review.map(x => `<li><span class="mono">${e(x.address)}</span> (${e(x.network)}): ${x.no_end ? 'has no last day' : x.expired ? 'ended on ' + e(x.valid_until) + ' and no longer counts' : 'ends on ' + e(x.valid_until)}. ${e(x.reason || 'No reason given')}</li>`).join('')}</ul><p class="hint">Add the address again to give it a new last day, or remove it.</p></div>` : '';
    const head = review + `<p class="hint">Blacklist: <b>${Number(d.counts.blacklist || 0)}</b> · Whitelist: <b>${Number(d.counts.whitelist || 0)}</b></p>`;
    if (!d.items.length) return head + '<p class="hint">No entries match.</p>';
    return head + '<div class="tablewrap"><table><thead><tr><th>List</th><th>Network</th><th>Address</th><th>Reason</th><th>Added</th>' +
      (canEdit ? '<th></th>' : '') + '</tr></thead><tbody>' + d.items.map(x =>
        `<tr><td><span class="badge ${x.list === 'blacklist' ? 'b-bad' : 'b-ok'}">${e(x.list)}</span></td><td>${e(x.network)}</td>` +
        `<td class="mono">${e(x.address)}</td><td>${e(x.reason || '—')}${x.valid_until ? `<br><span class="hint">${x.expired ? 'Ended' : 'Until'} ${e(x.valid_until)}</span>` : ''}</td><td><span class="hint">${e(x.added_by)}<br>${e(String(x.created_at).slice(0, 10))}</span></td>` +
        (canEdit ? `<td><button class="btn secondary sm" type="button" data-ol-del="${e(x.id)}">${armed === x.id ? 'Confirm remove' : 'Remove'}</button></td>` : '') +
        '</tr>').join('') + '</tbody></table></div>';
  }

  async function load() {
    if (!el('olTable')) return;
    const p = new URLSearchParams();
    if (el('olFilter').value) p.set('list', el('olFilter').value);
    if (el('olSearch').value.trim()) p.set('q', el('olSearch').value.trim());
    try { el('olTable').innerHTML = rowsHtml(await api('/api/v1/org-lists?' + p.toString())); }
    catch (err) { el('olTable').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  function show(text, kind) { const m = el('olMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  async function add(ev) {
    ev.preventDefault();
    const network = el('olNetwork').value.trim().toLowerCase(), text = el('olText').value.trim();
    if (!network || !text) return show('Enter a network and at least one address.', 'error');
    try {
      const r = await api('/api/v1/org-lists/bulk', {method: 'POST', body: JSON.stringify({list: el('olList').value, network, text, ...(el('olList').value === 'whitelist' && el('olUntil') && el('olUntil').value ? {valid_until: el('olUntil').value} : {})})});
      show(`${r.added} added.` + (r.invalid_count ? ` ${r.invalid_count} not valid for ${network}: ${r.invalid.join(', ')}` : ''), r.invalid_count ? 'error' : 'success');
      if (r.added) el('olText').value = '';
      load();
    } catch (err) { show(err.message, 'error'); }
  }

  async function click(ev) {
    const b = ev.target.closest('[data-ol-del]');
    if (!b) return;
    const id = b.dataset.olDel;
    if (armed !== id) { armed = id; return load(); }
    armed = null;
    try { await api(`/api/v1/org-lists/${encodeURIComponent(id)}`, {method: 'DELETE'}); } catch (err) { show(err.message, 'error'); }
    load();
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('olCard')) return;
    el('olForm').addEventListener('submit', add);
    el('olTable').addEventListener('click', click);
    el('olFilter').addEventListener('change', load);
    el('olSearch').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 300); });
    const onPage = () => { if ((location.hash || '').slice(1) === 'labels' && typeof signedInUser !== 'undefined' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.orgListsUx = {rowsHtml};
}());
