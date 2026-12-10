// AMLPro sign-in helpers: method tabs, password visibility, Caps Lock warning, one-time-code entry, live password
// rules and the Super Admin email test. Works on top of app.js; every action goes through app.js's own handlers.
'use strict';
(function () {
  const byId = id => document.getElementById(id);
  let emailCode = false;

  function visible(el) { return el && !el.classList.contains('hidden'); }

  function syncTabs() {
    const tabs = byId('authTabs'), login = byId('loginForm'), code = byId('codeForm');
    if (!tabs || !login || !code) return;
    const show = emailCode && (visible(login) || visible(code));
    tabs.classList.toggle('hidden', !show);
    byId('authScreen').classList.toggle('has-tabs', show);
    byId('tabPassword').setAttribute('aria-selected', String(!visible(code)));
    byId('tabCode').setAttribute('aria-selected', String(visible(code)));
  }

  function passwordToggle(input) {
    if (!input || input.dataset.pwToggle) return;
    input.dataset.pwToggle = '1';
    const wrap = document.createElement('span');
    wrap.className = 'pw-wrap';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'pw-toggle'; b.textContent = 'Show';
    b.setAttribute('aria-label', 'Show password'); b.setAttribute('aria-pressed', 'false');
    b.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      b.textContent = show ? 'Hide' : 'Show';
      b.setAttribute('aria-pressed', String(show));
      b.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      input.focus();
    });
    wrap.appendChild(b);
    const hint = document.querySelector(`[data-caps-for="${input.id}"]`);
    if (hint) {
      const check = ev => { if (ev.getModifierState) hint.classList.toggle('hidden', !ev.getModifierState('CapsLock')); };
      input.addEventListener('keydown', check); input.addEventListener('keyup', check);
      input.addEventListener('blur', () => hint.classList.add('hidden'));
    }
  }

  // Six digits typed or pasted: submit once (recovery codes, which contain letters, are submitted by the button).
  function codeField(input, form) {
    if (!input || !form) return;
    input.classList.add('code-field');
    input.addEventListener('input', () => {
      const raw = input.value.trim();
      if (/^[\d\s-]+$/.test(raw)) {
        const digits = raw.replace(/\D/g, '').slice(0, 6);
        if (digits !== input.value) input.value = digits;
        if (digits.length === 6 && !input.dataset.submitted) {
          input.dataset.submitted = '1';
          setTimeout(() => { delete input.dataset.submitted; }, 1500);
          form.requestSubmit ? form.requestSubmit() : form.querySelector('[type=submit]').click();
        }
      }
    });
  }

  function passwordRules() {
    const a = byId('resetPassword'), b = byId('resetPassword2'), list = byId('pwRules');
    if (!a || !b || !list) return;
    const update = () => {
      const v = a.value, checks = { len: v.length >= 12, upper: /[A-Z]/.test(v), lower: /[a-z]/.test(v), digit: /\d/.test(v), match: v.length > 0 && v === b.value };
      for (const li of list.children) li.classList.toggle('ok', !!checks[li.dataset.rule]);
      byId('resetSubmit').disabled = !Object.values(checks).every(Boolean);
    };
    a.addEventListener('input', update); b.addEventListener('input', update); update();
  }

  function trimEmail(id) {
    const el = byId(id);
    if (el) el.addEventListener('blur', () => { el.value = el.value.trim().toLowerCase(); });
  }

  async function emailHealth() {
    const text = byId('emailHealthText');
    if (!text) return;
    try {
      const o = await (await fetch('/api/v1/auth/options', { credentials: 'same-origin' })).json();
      text.textContent = o.email_code
        ? 'Email for sign-in codes and reset links is set up. Send yourself a test to confirm it arrives.'
        : 'Email is not set up: users cannot get sign-in codes or reset links. See docs/AUTHENTICATION_RBAC.md (Brevo).';
      byId('emailTestBtn').disabled = !o.email_code;
    } catch (e) { text.textContent = 'Could not read the email setting.'; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    fetch('/api/v1/auth/options', { credentials: 'same-origin' }).then(r => r.json()).then(o => { emailCode = !!(o && o.email_code); syncTabs(); }).catch(() => {});
    const observer = new MutationObserver(syncTabs);
    ['loginForm', 'codeForm', 'mfaForm', 'forgotForm'].forEach(id => byId(id) && observer.observe(byId(id), { attributes: true, attributeFilter: ['class'] }));
    byId('tabCode') && byId('tabCode').addEventListener('click', () => { if (!visible(byId('codeForm'))) byId('codeLink').click(); });
    byId('tabPassword') && byId('tabPassword').addEventListener('click', () => { if (visible(byId('codeForm'))) byId('codeBack').click(); });
    ['loginPassword', 'resetPassword', 'resetPassword2', 'currentPassword', 'newPassword', 'enrollPassword', 'suPassword', 'suPassword2'].forEach(id => passwordToggle(byId(id)));
    codeField(byId('codeValue'), byId('codeForm'));
    codeField(byId('mfaCode'), byId('mfaForm'));
    codeField(byId('enrollCode'), null);
    passwordRules();
    ['loginEmail', 'codeEmail', 'forgotEmail'].forEach(trimEmail);
    emailHealth();
    byId('emailTestBtn') && byId('emailTestBtn').addEventListener('click', async () => {
      const m = byId('emailTestMsg'), b = byId('emailTestBtn');
      b.disabled = true; msg(m, 'Sending…', '');
      try { const r = await api('/api/v1/auth/email/test', { method: 'POST' }); msg(m, `Test email sent to ${r.to}. Check the inbox and spam folder.`, 'success'); }
      catch (err) { msg(m, err.message, 'error'); }
      finally { b.disabled = false; }
    });
  });

  globalThis.loginUx = { syncTabs, passwordRules, codeField, setEmailCode: v => { emailCode = v; } };
})();
