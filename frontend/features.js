// AMLPro: module switches (S11.4). Hides menu items of modules the Super Admin turned off, and lets the
// Super Admin turn modules on or off in the Control centre. The server enforces the switch on every route;
// hiding here is only a convenience.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  let mods = [];
  const PARTS = {case_ai: () => el('caiBox'), risk_rules: () => el('rrForm') && el('rrForm').closest('.card')};

  function apply(list) {
    mods = list || [];
    for (const m of mods) {
      if (m.page) document.querySelectorAll(`.nav a[href="#${CSS.escape(m.page)}"]`).forEach(a => { a.style.display = m.enabled ? '' : 'none'; });
      const part = PARTS[m.key] && PARTS[m.key]();
      if (part) part.style.display = m.enabled ? '' : 'none';
    }
    notice();
  }

  function notice() {
    const page = (location.hash || '').slice(1);
    const off = mods.find(m => m.page && m.page === page && !m.enabled);
    const section = page && document.querySelector(`section.page[data-page="${CSS.escape(page)}"]`);
    if (!section) return;
    let box = section.querySelector(':scope > .module-off');
    if (off && !box) {
      box = document.createElement('div');
      box.className = 'module-off notice';
      section.prepend(box);
    }
    if (box) {
      box.style.display = off ? '' : 'none';
      if (off) box.textContent = `${off.name} is turned off by your administrator.`;
    }
  }

  function adminHtml(list) {
    const rows = list.map(m => `<tr><td><b>${e(m.name)}</b><div class="hint">${e(m.about || '')}</div></td>` +
      `<td>${m.server_disabled ? '<span class="badge b-warn">Off (server setting)</span>' :
        `<label class="hint"><input type="checkbox" data-feature="${e(m.key)}"${m.setting ? ' checked' : ''}> ${m.enabled ? 'On' : 'Off'}</label>`}</td>` +
      `<td class="hint">${m.updated_by ? e(m.updated_by) + '<br>' + e(String(m.updated_at || '').slice(0, 16).replace('T', ' ')) : 'Default (on)'}</td></tr>`).join('');
    return `<div class="tablewrap"><table><thead><tr><th>Module</th><th>Status</th><th>Last change</th></tr></thead><tbody>${rows}</tbody></table></div>` +
      '<p class="hint">Turning a module off blocks it on the server for everyone in your organisation and is recorded in the audit trail. ' +
      'Core investigation, screening, sanctions and cases cannot be turned off.</p>';
  }

  async function load() {
    if (typeof signedInUser === 'undefined' || !signedInUser) return;
    try {
      const d = await api('/api/v1/features');
      apply(d.modules);
      const box = el('ccFeatures');
      if (box && signedInUser.role === 'super_admin') box.innerHTML = adminHtml(d.modules);
    } catch (err) {
      const box = el('ccFeatures');
      if (box) box.innerHTML = `<p class="hint">${e(err.message)}</p>`;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const box = el('ccFeatures');
    if (box) box.addEventListener('change', async ev => {
      const input = ev.target.closest('[data-feature]');
      if (!input) return;
      const key = input.dataset.feature, on = input.checked;
      const name = (mods.find(m => m.key === key) || {}).name || key;
      input.disabled = true;
      try {
        await api(`/api/v1/admin/features/${encodeURIComponent(key)}`, {method: 'PUT', body: JSON.stringify({enabled: on})});
        if (typeof notify === 'function') notify(`${name} turned ${on ? 'on' : 'off'}.`, 'success');
      } catch (err) {
        input.checked = !on;
        if (typeof notify === 'function') notify(err.message, 'error');
      }
      load();
    });
    window.addEventListener('hashchange', notice);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); load(); } }, 500);
  });
  globalThis.featureSwitches = {apply, adminHtml};
}());
