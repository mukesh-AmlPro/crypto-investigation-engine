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


  function decodeBase64url(value) {
    const normalized = String(value).replace(/-/g, '+').replace(/_/g, '/');
    const binary = atob(normalized + '='.repeat((4 - normalized.length % 4) % 4));
    return Uint8Array.from(binary, ch => ch.charCodeAt(0));
  }

  function encodeBase64url(value) {
    let binary = '';
    for (const byte of new Uint8Array(value)) binary += String.fromCharCode(byte);
    return btoa(binary).replace(/\\+/g, '-').replace(/\\//g, '_').replace(/=+$/g, '');
  }

  function prepareRegistrationOptions(options) {
    const prepared = { ...options, challenge: decodeBase64url(options.challenge), user: { ...options.user, id: decodeBase64url(options.user.id) } };
    if (options.excludeCredentials) prepared.excludeCredentials = options.excludeCredentials.map(item => ({ ...item, id: decodeBase64url(item.id) }));
    return prepared;
  }

  function serializeRegistrationCredential(credential) {
    const response = credential.response;
    return {
      id: credential.id,
      rawId: encodeBase64url(credential.rawId),
      type: credential.type,
      response: {
        clientDataJSON: encodeBase64url(response.clientDataJSON),
        attestationObject: encodeBase64url(response.attestationObject),
        transports: typeof response.getTransports === 'function' ? response.getTransports() : []
      },
      clientExtensionResults: typeof credential.getClientExtensionResults === 'function' ? credential.getClientExtensionResults() : {}
    };
  }

  function createPasskeyManager({ apiCall, credentials, confirmRemove }) {
    const state = { status: 'loading', passkeys: [], message: '' };
    async function refresh() {
      state.status = 'loading'; state.message = '';
      try {
        const result = await apiCall('/api/v1/auth/passkeys');
        state.passkeys = Array.isArray(result.passkeys) ? result.passkeys : [];
        state.status = 'ready';
      } catch (error) {
        state.passkeys = [];
        state.status = error && error.status === 503 ? 'unavailable' : 'error';
        state.message = state.status === 'unavailable'
          ? 'Passkeys are not configured for this server. Ask your administrator whether this deployment supports them.'
          : (error && error.message ? error.message : 'Could not load passkeys.');
      }
      return state;
    }
    async function register(name) {
      const cleanName = String(name || '').trim();
      if (!cleanName || cleanName.length > 80) throw new Error('Enter a passkey name from 1 to 80 characters.');
      if (!credentials || typeof credentials.create !== 'function') throw new Error('This browser does not support passkey registration.');
      const started = await apiCall('/api/v1/auth/passkeys/registration/options', { method: 'POST', body: JSON.stringify({ name: cleanName }) });
      const credential = await credentials.create({ publicKey: prepareRegistrationOptions(started.options) });
      if (!credential) throw new Error('Passkey registration was cancelled.');
      await apiCall('/api/v1/auth/passkeys/registration/verify', { method: 'POST', body: JSON.stringify({
        challenge_id: started.challenge_id, name: cleanName, credential: serializeRegistrationCredential(credential)
      }) });
      return refresh();
    }
    async function remove(id, name) {
      if (!id || !confirmRemove('Remove the passkey “' + String(name || 'Unnamed passkey') + '” from this account?')) return false;
      await apiCall('/api/v1/auth/passkeys/' + encodeURIComponent(id), { method: 'DELETE' });
      await refresh();
      return true;
    }
    return { state, refresh, register, remove };
  }

  function mountPasskeyManager() {
    const host = byId('accountSecurity');
    if (!host || byId('passkeyManager')) return;
    const section = document.createElement('section');
    section.id = 'passkeyManager';
    section.className = 'card';
    section.setAttribute('aria-labelledby', 'passkeyHeading');
    section.innerHTML = '<div class="sectionhead"><div><h2 id="passkeyHeading">Passkeys</h2><small>Manage passkeys for your signed-in account. Passkeys are not used to sign in.</small></div></div>' +
      '<form id="passkeyForm" class="formrow"><label for="passkeyName">New passkey name</label><input id="passkeyName" class="field" maxlength="80" autocomplete="off" required><button id="passkeyEnroll" class="btn secondary" type="submit">Add passkey</button></form>' +
      '<p id="passkeyMessage" class="message" role="status" aria-live="polite">Loading passkeys…</p><ul id="passkeyList" aria-label="Your passkeys"></ul>' +
      '<p class="hint">Adding or removing a passkey requires recent authentication. AMLPro will request the existing password or MFA step-up if needed.</p>';
    const before = byId('securityMessage');
    host.insertBefore(section, before || null);
    const apiCall = globalThis.api;
    if (typeof apiCall !== 'function') {
      byId('passkeyMessage').textContent = 'Passkey management is unavailable until you sign in.';
      return;
    }
    const credentialApi = globalThis.navigator && globalThis.navigator.credentials;
    const manager = createPasskeyManager({ apiCall, credentials: credentialApi, confirmRemove: message => globalThis.confirm(message) });
    function render() {
      const status = manager.state.status, message = byId('passkeyMessage'), list = byId('passkeyList'), form = byId('passkeyForm');
      list.replaceChildren();
      if (status === 'loading') message.textContent = 'Loading passkeys…';
      else if (status === 'unavailable') message.textContent = manager.state.message;
      else if (status === 'error') message.textContent = manager.state.message;
      else message.textContent = manager.state.passkeys.length ? 'Passkeys registered to this account:' : 'No passkeys are registered to this account.';
      const supported = credentialApi && typeof credentialApi.create === 'function';
      byId('passkeyEnroll').disabled = !supported || status !== 'ready';
      if (!supported && status === 'ready') message.textContent = 'This browser does not support passkey registration. You can still view or remove existing passkeys.';
      for (const item of manager.state.passkeys) {
        const row = document.createElement('li'), label = document.createElement('span'), remove = document.createElement('button');
        label.textContent = String(item.name || 'Unnamed passkey') + ' · added ' + String(item.created_at || 'date unavailable') +
          (item.last_used_at ? ' · last used ' + String(item.last_used_at) : ' · not used yet');
        remove.type = 'button'; remove.className = 'btn secondary'; remove.textContent = 'Remove';
        remove.setAttribute('aria-label', 'Remove passkey ' + String(item.name || 'Unnamed passkey'));
        remove.addEventListener('click', async () => {
          remove.disabled = true;
          try { await manager.remove(item.id, item.name); render(); }
          catch (error) { message.textContent = error && error.message ? error.message : 'Could not remove this passkey.'; }
          finally { remove.disabled = false; }
        });
        row.append(label, remove); list.appendChild(row);
      }
    }
    byId('passkeyForm').addEventListener('submit', async event => {
      event.preventDefault();
      const button = byId('passkeyEnroll'), input = byId('passkeyName'), message = byId('passkeyMessage');
      button.disabled = true; message.textContent = 'Starting passkey registration…';
      try {
        await manager.register(input.value);
        input.value = ''; render();
      } catch (error) {
        message.textContent = error && error.message ? error.message : 'Passkey registration did not complete.';
      } finally { button.disabled = false; }
    });
    manager.refresh().then(render);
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
    mountPasskeyManager();
    byId('emailTestBtn') && byId('emailTestBtn').addEventListener('click', async () => {
      const m = byId('emailTestMsg'), b = byId('emailTestBtn');
      b.disabled = true; msg(m, 'Sending…', '');
      try { const r = await api('/api/v1/auth/email/test', { method: 'POST' }); msg(m, `Test email sent to ${r.to}. Check the inbox and spam folder.`, 'success'); }
      catch (err) { msg(m, err.message, 'error'); }
      finally { b.disabled = false; }
    });
  });

  globalThis.loginUx = { syncTabs, passwordRules, codeField, setEmailCode: v => { emailCode = v; }, passkeyTest: { decodeBase64url, encodeBase64url, prepareRegistrationOptions, serializeRegistrationCredential, createPasskeyManager } };
})();
