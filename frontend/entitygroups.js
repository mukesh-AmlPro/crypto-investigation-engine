// AMLPro S7.22: private entity groups and their dashboard (Saved investigations page).
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));

  function listHtml(d) {
    if (!d.groups.length) return '<p class="hint">No groups yet.</p>';
    return '<ul style="margin:0 0 0 18px">' + d.groups.map(g => `<li><button class="link" type="button" data-eg="${e(g.id)}">${e(g.name)}</button> · ${e(g.kind)} · ${e(g.members)} address(es)</li>`).join('') + '</ul>';
  }

  function dashHtml(d) {
    const s = d.summary;
    return `<h3 style="font-size:14px">${e(d.group.name)} <span class="hint">${e(d.group.kind)}</span></h3>` +
      `<p class="hint">${e(s.members)} address(es) on ${s.networks.map(e).join(', ') || 'no network'} · ${e(s.sanctions_matches)} sanctions match(es) · labels: ` +
      (Object.entries(s.label_categories).map(([k, v]) => `${e(k)} ${e(v)}`).join(', ') || 'none') + '</p>' +
      (d.source_conflicts ? `<div class="notice">${e(d.source_conflicts.note)}</div>` : '') +
      (d.members.length ? '<div class="tablewrap"><table><thead><tr><th>Network</th><th>Address</th><th>Basis</th><th>Labels</th><th>Sanctions</th><th>Tier</th><th></th></tr></thead><tbody>' +
        d.members.map(m => `<tr><td>${e(m.network)}</td><td class="mono">${e(m.address)}</td><td>${e(m.basis)}</td><td>${m.labels.map(l => e(l.label)).join(', ') || '—'}</td>` +
          `<td>${e(m.sanctions)}</td><td>${e(m.workspace_tier || '—')}</td><td><button class="btn secondary sm" type="button" data-eg-rm="${e(m.network)}|${e(m.address)}">Remove</button></td></tr>`).join('') + '</tbody></table></div>' : '') +
      `<form data-role="eg-add" class="formrow mt"><input class="field" required pattern="[a-z0-9-]{2,40}" placeholder="Network, e.g. tron" data-role="eg-net" aria-label="Network" style="width:150px">` +
      `<input class="field" required placeholder="Address" data-role="eg-addr" aria-label="Address" style="flex:1"><input class="field" required minlength="5" placeholder="Basis: why it belongs here" data-role="eg-basis" aria-label="Basis" style="flex:1">` +
      `<button class="btn secondary" type="submit">Add address</button></form><p class="hint">${e(d.note)}</p>`;
  }

  function show(text, kind) { const m = el('egMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  async function load() {
    try { el('egList').innerHTML = listHtml(await api('/api/v1/workspace/entity-groups')); }
    catch (err) { el('egList').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function open(gid) {
    try {
      el('egDash').innerHTML = dashHtml(await api('/api/v1/workspace/entity-groups/' + encodeURIComponent(gid)));
      const f = el('egDash').querySelector('[data-role="eg-add"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        try { await api(`/api/v1/workspace/entity-groups/${encodeURIComponent(gid)}/members`, {method: 'POST', body: JSON.stringify({
          network: f.querySelector('[data-role="eg-net"]').value.trim(), address: f.querySelector('[data-role="eg-addr"]').value.trim(),
          basis: f.querySelector('[data-role="eg-basis"]').value.trim()})}); open(gid); load(); }
        catch (err) { show(err.message, 'error'); }
      };
      el('egDash').querySelectorAll('[data-eg-rm]').forEach(b => b.addEventListener('click', async () => {
        const [net, addr] = b.dataset.egRm.split('|');
        try { await api(`/api/v1/workspace/entity-groups/${encodeURIComponent(gid)}/members/${encodeURIComponent(net)}/${encodeURIComponent(addr)}`, {method: 'DELETE'}); open(gid); load(); }
        catch (err) { show(err.message, 'error'); }
      }));
    } catch (err) { show(err.message, 'error'); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('egForm')) return;
    el('egForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      try { const g = await api('/api/v1/workspace/entity-groups', {method: 'POST', body: JSON.stringify({name: el('egName').value.trim(), kind: el('egKind').value})});
        el('egName').value = ''; show(`Group "${g.name}" created.`, 'success'); load(); open(g.id); }
      catch (err) { show(err.message, 'error'); }
    });
    el('egList').addEventListener('click', ev => { const b = ev.target && ev.target.closest ? ev.target.closest('[data-eg]') : null; if (b) open(b.dataset.eg); });
    const onPage = () => { if ((location.hash || '').slice(1) === 'investigations' && typeof signedInUser !== 'undefined' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.entityGroupsUx = {listHtml, dashHtml};
})();
