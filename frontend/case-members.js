// S1.12.01: share a case with named teammates (viewer or editor). Access is enforced on the server.
'use strict';
(function () {
  const url = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/members';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  function rows(items, canManage) {
    if (!items.length) return '<p class="hint">Not shared. Only the owner, assignee, reviewer and the Super Admin can open this case.</p>';
    return '<ul style="margin:6px 0 0 18px">' + items.map(m => `<li>${esc(m.email)} · ${m.access === 'editor' ? 'can edit' : 'can view'}` +
      (canManage ? ` <button class="secondary" type="button" data-remove-member="${esc(m.user_id)}">Remove</button>` : '') + '</li>').join('') + '</ul>';
  }
  function ensurePanel() {
    let panel = document.getElementById('caseMembersPanel');
    const detail = document.getElementById('caseDetail');
    if (panel || !detail) return panel;
    panel = document.createElement('div');
    panel.id = 'caseMembersPanel';
    panel.style.cssText = 'margin-top:14px;border-top:1px solid var(--line);padding-top:12px';
    panel.innerHTML = '<h3 style="margin:0 0 4px">Shared with</h3><div data-role="list"></div>' +
      '<form data-role="form" class="hidden" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">' +
      '<input class="field" type="email" required placeholder="Teammate email" aria-label="Teammate email" data-role="email">' +
      '<select class="field" data-role="access" aria-label="Access"><option value="viewer">Can view</option><option value="editor">Can edit</option></select>' +
      '<button type="submit">Share</button></form><div class="message hidden" data-role="msg"></div>';
    detail.append(panel);
    return panel;
  }
  function show(panel, text, kind) {
    const m = panel.querySelector('[data-role="msg"]');
    m.textContent = text; m.className = 'message ' + (kind || 'info');
  }
  async function load(id) {
    const panel = ensurePanel();
    if (!panel || !id) return;
    try {
      const d = await api(url(id));
      panel.querySelector('[data-role="list"]').innerHTML = rows(d.items || [], d.can_manage);
      panel.querySelector('[data-role="form"]').classList.toggle('hidden', !d.can_manage);
      panel.querySelector('[data-role="msg"]').className = 'message hidden';
      panel.querySelectorAll('[data-remove-member]').forEach(b => b.addEventListener('click', async () => {
        b.disabled = true;
        try { await api(url(id) + '/' + encodeURIComponent(b.dataset.removeMember), {method: 'DELETE'}); await load(id); }
        catch (e) { show(panel, e.message, 'error'); b.disabled = false; }
      }));
      const form = panel.querySelector('[data-role="form"]');
      form.onsubmit = async ev => {
        ev.preventDefault();
        try {
          await api(url(id), {method: 'POST', body: JSON.stringify({email: form.querySelector('[data-role="email"]').value.trim(),
            access: form.querySelector('[data-role="access"]').value})});
          form.reset(); await load(id); show(panel, 'Shared. The teammate sees the case on their next refresh.', 'success');
        } catch (e) { show(panel, e.message, 'error'); }
      };
    } catch (e) { show(panel, e.message, 'error'); }
  }
  function install() {
    ensurePanel();
    const currentOpen = globalThis.openCase;
    if (typeof currentOpen === 'function' && !currentOpen.__s112MembersWrapped) {
      const wrapped = async function (id, ...args) {
        const result = await currentOpen.call(this, id, ...args);
        await load(id || (typeof selectedCaseId !== 'undefined' ? selectedCaseId : ''));
        return result;
      };
      wrapped.__s112MembersWrapped = true;
      wrapped.__s88DecisionWrapped = currentOpen.__s88DecisionWrapped;
      globalThis.openCase = wrapped;
    }
  }
  globalThis.caseMembersUi = {url, rows};
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, {once: true});
    else install();
  }
})();
