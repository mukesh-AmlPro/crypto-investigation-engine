// AMLPro self sign-up: create account -> verify email code -> wait for Super Admin approval; and the admin's
// "Sign-up requests" list. Uses app.js helpers (api, msg, showAuth, escapeHtml, $).
'use strict';
(function () {
  const byId = id => document.getElementById(id);
  const forms = ['signupForm', 'verifyForm'];

  function showOnly(id) {
    showAuth('none');
    ['loginForm', 'codeForm', 'forgotForm', 'resetForm', 'mfaForm', 'enrollPanel', ...forms].forEach(f => byId(f) && byId(f).classList.add('hidden'));
    byId(id).classList.remove('hidden');
    byId('authLinks').classList.add('hidden');
    if (byId('signupBtnWrap')) byId('signupBtnWrap').classList.add('hidden');
    byId('authTitle').textContent = id === 'signupForm' ? 'Create account' : 'Verify your email';
    byId('authSubtitle').textContent = id === 'signupForm' ? 'Request access to AMLPro Crypto Investigator.' : 'One step left before the Super Admin reviews your request.';
  }

  function rules(a, b, list, button) {
    const update = () => {
      const v = a.value, ok = { len: v.length >= 12, upper: /[A-Z]/.test(v), lower: /[a-z]/.test(v), digit: /\d/.test(v), match: v.length > 0 && v === b.value };
      for (const li of list.children) li.classList.toggle('ok', !!ok[li.dataset.rule]);
      button.disabled = !Object.values(ok).every(Boolean);
      const why = byId(button.id === 'suSubmit' ? 'suWhy' : '');
      if (why) {
        const left = [...list.children].filter(li => !ok[li.dataset.rule]).map(li => li.textContent.toLowerCase());
        why.textContent = left.length && (a.value || b.value) ? 'To continue, the password still needs: ' + left.join(', ') + '.' : '';
      }
    };
    a.addEventListener('input', update); b.addEventListener('input', update); update();
  }

  function openVerify(email) {
    showOnly('verifyForm');
    byId('vfEmail').value = email || '';
    byId('vfEmail').classList.toggle('hidden', !!email);
    byId('vfEmailText').textContent = email || 'your email';
    (email ? byId('vfCode') : byId('vfEmail')).focus();
  }

  function rows(items) {
    if (!items.length) return '<div class="empty">No sign-up requests.</div>';
    const label = { pending: 'Waiting for approval', unverified: 'Email not verified yet', rejected: 'Rejected' };
    return table(['Name', 'Email', 'Organisation', 'Requested', 'Status', ''], items.map(u => [
      escapeHtml(u.display_name), escapeHtml(u.email), escapeHtml(u.organization || '—'), escapeHtml(fmtTime(u.created_at)),
      `<span class="tag">${escapeHtml(label[u.signup_status] || u.signup_status)}</span>`,
      (u.signup_status === 'pending' || u.signup_status === 'rejected' ? `<button class="btn" type="button" data-su-approve="${escapeHtml(u.id)}">Approve</button> ` : '') +
      (u.signup_status !== 'rejected' ? `<button class="btn secondary" type="button" data-su-reject="${escapeHtml(u.id)}">Reject</button>` : '')]));
  }

  async function refreshSignups() {
    const box = byId('signupList'), shell = byId('appShell');
    if (!box || !shell || shell.classList.contains('hidden') || !document.querySelector('.admin-only:not(.hidden)')) return;
    try {
      const d = await api('/api/v1/auth/signups');
      byId('signupAdmin').classList.remove('hidden');
      box.innerHTML = rows(d.items || []);
      const pending = (d.items || []).filter(u => u.signup_status === 'pending').length;
      const nav = document.querySelector('a[href="#userAdmin"]');
      if (nav) nav.dataset.badge = pending ? String(pending) : '';
    } catch (e) { byId('signupAdmin').classList.add('hidden'); }
  }

  globalThis.signupUx = { rows, refreshSignups };

  document.addEventListener('DOMContentLoaded', () => {
    if (!byId('signupForm')) return;
    fetch('/api/v1/auth/options', { credentials: 'same-origin' }).then(r => r.json()).then(o => {
      const on = !!(o && o.signup);
      byId('signupLinkWrap').classList.add('hidden');  // the full-width button below is the one visible entry point
      if (byId('signupBtnWrap')) byId('signupBtnWrap').classList.toggle('hidden', !on);
      if (on && location.hash === '#signup') byId('signupLink').click();  // home page "Get Started" opens the form
      byId('noSignupHint').classList.toggle('hidden', on);
    }).catch(() => byId('noSignupHint').classList.remove('hidden'));

    const original = showAuth;
    showAuth = function (mode) {
      original(mode);
      if (mode !== 'none') {
        forms.forEach(f => byId(f).classList.add('hidden')); byId('authLinks').classList.remove('hidden');
        byId('authTitle').textContent = 'Sign in'; byId('authSubtitle').textContent = 'Sign in to AMLPro Crypto Investigator.';
      }
    };

    rules(byId('suPassword'), byId('suPassword2'), byId('suRules'), byId('suSubmit'));
    byId('signupLink').addEventListener('click', e => { e.preventDefault(); byId('loginMessage').classList.add('hidden'); showOnly('signupForm'); byId('suName').focus(); });
    if (byId('signupBtn')) byId('signupBtn').addEventListener('click', () => byId('signupLink').click());
    byId('suBack').addEventListener('click', () => showAuth('login'));
    byId('vfBack').addEventListener('click', () => showAuth('login'));
    byId('suHaveCode').addEventListener('click', () => openVerify(byId('suEmail').value.trim().toLowerCase()));

    byId('signupForm').addEventListener('submit', async e => {
      e.preventDefault();
      const email = byId('suEmail').value.trim().toLowerCase();
      byId('suSubmit').disabled = true;
      try {
        const r = await api('/api/v1/auth/signup', { method: 'POST', body: JSON.stringify({
          display_name: byId('suName').value.trim(), email, organization: byId('suOrg').value.trim(), password: byId('suPassword').value,
          accept_terms: !!(byId('suTerms') && byId('suTerms').checked) }) });
        byId('suPassword').value = ''; byId('suPassword2').value = '';
        msg(byId('loginMessage'), r.message, 'success');
        openVerify(email);
      } catch (err) { msg(byId('loginMessage'), err.message, 'error'); byId('suSubmit').disabled = false; }
    });

    byId('verifyForm').addEventListener('submit', async e => {
      e.preventDefault();
      byId('vfSubmit').disabled = true;
      try {
        const r = await api('/api/v1/auth/signup/verify', { method: 'POST', body: JSON.stringify({ email: byId('vfEmail').value.trim().toLowerCase(), code: byId('vfCode').value.trim() }) });
        byId('vfCode').value = '';
        showAuth('login');
        byId('loginEmail').value = byId('vfEmail').value.trim().toLowerCase();
        msg(byId('loginMessage'), r.message, 'success');
      } catch (err) { msg(byId('loginMessage'), err.message, 'error'); }
      finally { byId('vfSubmit').disabled = false; }
    });

    byId('vfResend').addEventListener('click', async () => {
      const email = byId('vfEmail').value.trim().toLowerCase();
      if (!email) { byId('vfEmail').classList.remove('hidden'); byId('vfEmail').focus(); return; }
      byId('vfResend').disabled = true;
      try { const r = await api('/api/v1/auth/signup/resend', { method: 'POST', body: JSON.stringify({ email }) }); msg(byId('loginMessage'), r.message, 'success'); }
      catch (err) { msg(byId('loginMessage'), err.message, 'error'); }
      finally { setTimeout(() => { byId('vfResend').disabled = false; }, 30000); }
    });
    if (globalThis.loginUx) globalThis.loginUx.codeField(byId('vfCode'), byId('verifyForm'));

    byId('refreshSignups').addEventListener('click', refreshSignups);
    byId('signupList').addEventListener('click', async ev => {
      const a = ev.target.closest('[data-su-approve]'), r = ev.target.closest('[data-su-reject]');
      if (!a && !r) return;
      const m = byId('signupMessage');
      try {
        if (a) { await api(`/api/v1/auth/signups/${encodeURIComponent(a.dataset.suApprove)}/approve`, { method: 'POST' }); msg(m, 'Approved. The person has been emailed and can sign in now.', 'success'); }
        else {
          const reason = prompt('Reason for rejecting (optional, sent to the person):') ?? null;
          if (reason === null) return;
          await api(`/api/v1/auth/signups/${encodeURIComponent(r.dataset.suReject)}/reject`, { method: 'POST', body: JSON.stringify({ reason }) });
          msg(m, 'Request rejected.', 'success');
        }
        await refreshSignups();
        if (typeof refreshUsers === 'function') await refreshUsers();
      } catch (err) { msg(m, err.message, 'error'); }
    });
    const users = byId('refreshUsers');
    if (users) users.addEventListener('click', refreshSignups);
    const nav = document.querySelector('a[href="#userAdmin"]');
    if (nav) nav.addEventListener('click', refreshSignups);
    setInterval(refreshSignups, 60000);
    setTimeout(refreshSignups, 3000);
  });
})();
