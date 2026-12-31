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
    return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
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

  function createScopedTokenManager({ apiCall, confirmRevoke }) {
    const state = { status: 'loading', items: [], error: '', oneTimeSecret: '', secretName: '' };
    async function refresh() {
      state.status = 'loading'; state.error = '';
      try {
        const result = await apiCall('/api/v1/tokens');
        state.items = (Array.isArray(result.items) ? result.items : []).map(item => ({
          id: item.id, name: item.name, scopes: Array.isArray(item.scopes) ? item.scopes : [],
          created_at: item.created_at, expires_at: item.expires_at,
          last_used_at: item.last_used_at, revoked_at: item.revoked_at
        }));
        state.status = 'ready';
      } catch (error) {
        state.items = [];
        state.status = 'error';
        state.error = error && error.message ? error.message : 'Could not load scoped API tokens.';
      }
      return state;
    }
    async function create({ name, scopes, expiresInDays }) {
      if (state.oneTimeSecret) throw new Error('Clear the existing one-time token before creating another.');
      const cleanName = String(name || '').trim();
      const allowed = ['wallet:read', 'trace:read'];
      const uniqueScopes = Array.isArray(scopes) ? [...new Set(scopes)] : [];
      const days = Number(expiresInDays);
      if (!cleanName || cleanName.length > 64) throw new Error('Enter a token name from 1 to 64 characters.');
      if (!uniqueScopes.length || uniqueScopes.some(scope => !allowed.includes(scope))) throw new Error('Select one or more supported read-only scopes.');
      if (!Number.isInteger(days) || days < 1 || days > 90) throw new Error('Expiry must be between 1 and 90 days.');
      const result = await apiCall('/api/v1/tokens', { method: 'POST', body: JSON.stringify({
        name: cleanName, scopes: uniqueScopes, expires_in_days: days
      }) });
      if (typeof result.token !== 'string' || !result.token.startsWith('amlpro_at_')) {
        throw new Error('Token creation returned no one-time secret. Check the token list and revoke any unintended token before retrying.');
      }
      state.oneTimeSecret = result.token;
      state.secretName = result.name || cleanName;
      await refresh();
      return state;
    }
    async function revoke(id, name) {
      if (!id || !confirmRevoke('Revoke the scoped API token “' + String(name || 'Unnamed token') + '”? Existing client requests will stop working.')) return false;
      await apiCall('/api/v1/tokens/' + encodeURIComponent(id), { method: 'DELETE' });
      await refresh();
      return true;
    }
    function dismissSecret() {
      state.oneTimeSecret = '';
      state.secretName = '';
    }
    return { state, refresh, create, revoke, dismissSecret };
  }

  function mountScopedTokenManager() {
    const host = byId('accountSecurityCard');
    if (!host || byId('scopedTokenManager')) return;
    const section = document.createElement('section');
    section.id = 'scopedTokenManager';
    section.className = 'card';
    section.setAttribute('aria-labelledby', 'scopedTokenHeading');
    section.innerHTML = '<div class="sectionhead"><div><h2 id="scopedTokenHeading">Scoped API tokens</h2><small>Create read-only wallet or trace tokens for API clients. They do not grant browser-session access.</small></div><button id="scopedTokenRefresh" class="btn secondary" type="button">Refresh tokens</button></div>' +
      '<form id="scopedTokenForm" class="formrow"><label for="scopedTokenName">Token name</label><input id="scopedTokenName" class="field" maxlength="64" autocomplete="off" required>' +
      '<fieldset><legend>Read-only scopes</legend><label><input id="scopeWalletRead" type="checkbox"> Wallet data (<code>wallet:read</code>)</label>' +
      '<label><input id="scopeTraceRead" type="checkbox"> Fund trace (<code>trace:read</code>)</label></fieldset>' +
      '<label for="scopedTokenExpiry">Expires after</label><select id="scopedTokenExpiry" class="field"><option value="30">30 days</option><option value="7">7 days</option><option value="90">90 days</option></select>' +
      '<button id="scopedTokenCreate" class="btn secondary" type="submit">Create token</button></form>' +
      '<div id="scopedTokenMessage" class="message" role="status" aria-live="polite">Loading scoped API tokens…</div>' +
      '<div id="scopedTokenReveal" class="notice hidden" role="alert"><strong>Copy this token now. It is shown once.</strong><p>It will not be stored by AMLPro and cannot be recovered after closing this panel. Treat it like a password; do not put it in logs or tickets.</p>' +
      '<label for="scopedTokenSecret">One-time bearer token</label><textarea id="scopedTokenSecret" class="field" readonly autocomplete="off" spellcheck="false" rows="3"></textarea>' +
      '<button id="scopedTokenDismiss" class="btn secondary" type="button">Clear one-time token</button></div>' +
      '<ul id="scopedTokenList" aria-label="Your scoped API tokens"></ul>' +
      '<p class="hint">Supported scopes are read-only: wallet:read and trace:read. Each token expires within 1–90 days. Recent authentication is required to create or revoke a token. The token secret is never shown in the list.</p>';
    const before = byId('securityMessage');
    host.insertBefore(section, before || null);
    const apiCall = globalThis.api;
    if (typeof apiCall !== 'function') {
      byId('scopedTokenMessage').textContent = 'Scoped token management is unavailable until you sign in.';
      return;
    }
    const manager = createScopedTokenManager({ apiCall, confirmRevoke: message => globalThis.confirm(message) });
    const reveal = byId('scopedTokenReveal'), secret = byId('scopedTokenSecret');
    function render() {
      if (!section.isConnected) return;
      const message = byId('scopedTokenMessage'), list = byId('scopedTokenList');
      list.replaceChildren();
      if (manager.state.status === 'loading') message.textContent = 'Loading scoped API tokens…';
      else if (manager.state.status === 'error') message.textContent = manager.state.error;
      else if (!manager.state.items.length) message.textContent = 'No scoped API tokens are registered to this account.';
      else message.textContent = 'Tokens registered to this account:';
      reveal.classList.toggle('hidden', !manager.state.oneTimeSecret);
      secret.value = manager.state.oneTimeSecret;
      const createButton = byId('scopedTokenCreate');
      createButton.disabled = manager.state.status !== 'ready' || !!manager.state.oneTimeSecret;
      for (const item of manager.state.items) {
        const row = document.createElement('li'), details = document.createElement('span'), revoke = document.createElement('button');
        details.textContent = String(item.name || 'Unnamed token') + ' · scopes: ' + item.scopes.join(', ') +
          ' · created ' + String(item.created_at || 'unavailable') + ' · expires ' + String(item.expires_at || 'unavailable') +
          (item.last_used_at ? ' · last used ' + String(item.last_used_at) : ' · not used yet') +
          (item.revoked_at ? ' · revoked ' + String(item.revoked_at) : ' · not revoked');
        if (!item.revoked_at) {
          revoke.type = 'button'; revoke.className = 'btn secondary'; revoke.textContent = 'Revoke';
          revoke.setAttribute('aria-label', 'Revoke scoped API token ' + String(item.name || 'Unnamed token'));
          revoke.addEventListener('click', async () => {
            revoke.disabled = true;
            try { await manager.revoke(item.id, item.name); render(); }
            catch (error) { message.textContent = error && error.message ? error.message : 'Could not revoke this API token.'; }
            finally { revoke.disabled = false; }
          });
        }
        row.append(details);
        if (!item.revoked_at) row.append(revoke);
        list.appendChild(row);
      }
    }
    byId('scopedTokenForm').addEventListener('submit', async event => {
      event.preventDefault();
      const button = byId('scopedTokenCreate'), message = byId('scopedTokenMessage');
      const scopes = [];
      if (byId('scopeWalletRead').checked) scopes.push('wallet:read');
      if (byId('scopeTraceRead').checked) scopes.push('trace:read');
      button.disabled = true; message.textContent = 'Creating scoped API token…';
      try {
        await manager.create({name: byId('scopedTokenName').value, scopes, expiresInDays: byId('scopedTokenExpiry').value});
        if (!section.isConnected) { manager.dismissSecret(); return; }
        byId('scopedTokenName').value = '';
        render();
      } catch (error) { message.textContent = error && error.message ? error.message : 'Could not create this API token.'; }
      finally { button.disabled = false; }
    });
    byId('scopedTokenRefresh').addEventListener('click', async () => {
      const button = byId('scopedTokenRefresh');
      button.disabled = true;
      await manager.refresh(); render(); button.disabled = false;
    });
    byId('scopedTokenDismiss').addEventListener('click', () => { manager.dismissSecret(); render(); byId('scopedTokenMessage').textContent = 'One-time token cleared from this page.'; });
    const clearSecret = () => { manager.dismissSecret(); secret.value = ''; reveal.classList.add('hidden'); };
    const onNavigate = () => { if (globalThis.location?.hash !== '#accountSecurity') clearSecret(); };
    globalThis.addEventListener?.('hashchange', onNavigate);
    document.addEventListener('amlpro:workspace-hidden', () => {
      globalThis.removeEventListener?.('hashchange', onNavigate);
      clearSecret();
    }, { once: true });
    manager.refresh().then(render);
  }

  function mountPasskeyManager() {
    const host = byId('accountSecurityCard');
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
      if (!section.isConnected) return;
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
    document.addEventListener('amlpro:workspace-ready', () => {
      mountPasskeyManager();
      mountScopedTokenManager();
    });
    document.addEventListener('amlpro:workspace-hidden', () => {
      byId('passkeyManager')?.remove();
      byId('scopedTokenManager')?.remove();
    });
    byId('emailTestBtn') && byId('emailTestBtn').addEventListener('click', async () => {
      const m = byId('emailTestMsg'), b = byId('emailTestBtn');
      b.disabled = true; msg(m, 'Sending…', '');
      try { const r = await api('/api/v1/auth/email/test', { method: 'POST' }); msg(m, `Test email sent to ${r.to}. Check the inbox and spam folder.`, 'success'); }
      catch (err) { msg(m, err.message, 'error'); }
      finally { b.disabled = false; }
    });
  });

  globalThis.loginUx = { syncTabs, passwordRules, codeField, setEmailCode: v => { emailCode = v; }, passkeyTest: { decodeBase64url, encodeBase64url, prepareRegistrationOptions, serializeRegistrationCredential, createPasskeyManager }, tokenTest: { createScopedTokenManager } };
})();
