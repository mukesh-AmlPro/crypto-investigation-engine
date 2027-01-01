// AMLPro in-app notifications: a bell in the header for every signed-in user.
// Shows open monitoring alerts (same visibility rules as the alert hub), support answers not read yet and, for admins,
// sign-up requests waiting for approval and support requests waiting for an answer. Polls every 60 s while the tab is visible and shows a short toast when something new arrives.
// Uses app.js helpers (api, escapeHtml, fmtTime). No data leaves the AMLPro API.
'use strict';
(function () {
  const byId = id => document.getElementById(id);
  const SEV = { critical: 4, high: 3, medium: 2, low: 1 };
  let seen = null, timer = null, open = false;

  function signedIn() {
    const shell = byId('appShell');
    return shell && !shell.classList.contains('hidden');
  }
  let generation = 0, owner = null;

  function clearInbox() {
    generation++;
    owner = seen = null;
    clearInterval(timer);
    if (!byId('notifBell')) return;
    toggle(false);
    byId('notifList').innerHTML = '';
    byId('notifCount').textContent = '';
    byId('notifCount').classList.add('hidden');
    byId('notifBell').setAttribute('aria-label', 'Notifications');
    const toast = byId('notifToast');
    clearTimeout(toast._h);
    toast.classList.add('hidden');
    toast.innerHTML = '';
  }

  function mount() {
    const tools = document.querySelector('.user-tools');
    if (!tools || byId('notifBell')) return;
    const wrap = document.createElement('div');
    wrap.className = 'notif';
    wrap.innerHTML = '<button class="notif-btn" id="notifBell" type="button" aria-haspopup="dialog" aria-controls="notifPanel" aria-expanded="false" aria-label="Notifications">' +
      '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>' +
      '<span class="notif-count hidden" id="notifCount"></span></button>' +
      '<div class="notif-panel hidden" id="notifPanel" role="dialog" aria-label="Notifications"><div class="notif-head"><b>Notifications</b>' +
      '<a href="#watchlist" id="notifAll">Open alert hub</a>' +
      '<button type="button" id="notifClose" aria-label="Close notifications">&times;</button></div><div id="notifList" class="notif-list"><div class="notif-empty">Loading…</div></div></div>';
    tools.insertBefore(wrap, tools.firstChild);
    const toast = document.createElement('div');
    toast.className = 'notif-toast hidden'; toast.id = 'notifToast'; toast.setAttribute('role', 'status'); toast.setAttribute('aria-live', 'polite');
    document.body.appendChild(toast);
    byId('notifBell').addEventListener('click', e => { e.stopPropagation(); toggle(!open); });
    wrap.addEventListener('click', e => {
      const notice = e.target.closest('[data-label-notice-id]');
      if (notice) api(`/api/v1/labels/notifications/${encodeURIComponent(notice.dataset.labelNoticeId)}/read`, { method: 'POST' }).catch(() => {});
    });
    byId('notifAll').addEventListener('click', () => toggle(false));
    document.addEventListener('click', e => { if (open && !wrap.contains(e.target)) toggle(false); });
    document.addEventListener('focusin', e => { if (open && !wrap.contains(e.target)) toggle(false); });
    const dismiss = () => { toggle(false); byId('notifBell').focus(); };
    byId('notifClose').addEventListener('click', dismiss);
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && open) dismiss(); });
  }

  function toggle(state) {
    open = state;
    byId('notifPanel').classList.toggle('hidden', !open);
    byId('notifBell').setAttribute('aria-expanded', String(open));
    if (open) {
      byId('notifAll').focus({preventScroll: true});
      showWholePanel();
      refresh();
    }
  }

  // On short screens the panel hangs from a tall, wrapped header; once the page has scrolled a little, its top sat above the screen.
  function showWholePanel() {
    const panel = byId('notifPanel');
    if (!panel.getBoundingClientRect || !panel.scrollIntoView) return;
    const r = panel.getBoundingClientRect();
    // 'nearest' does nothing when the panel and its margin exactly fill a short screen, so a top above the screen aligns the top.
    if (r.top < 0) panel.scrollIntoView({block: 'start', inline: 'nearest', behavior: 'instant'});
    else if (r.bottom > window.innerHeight) panel.scrollIntoView({block: 'nearest', inline: 'nearest', behavior: 'instant'});
  }

  function item(n) {
    const noticeId = n.noticeId ? ` data-label-notice-id="${escapeHtml(n.noticeId)}"` : '';
    return `<a class="notif-item sev-${escapeHtml(n.sev)}"${noticeId} href="${escapeHtml(n.href)}"><span class="notif-dot" aria-hidden="true"></span>` +
      `<span class="notif-body"><b>${escapeHtml(n.title)}</b><small>${escapeHtml(n.sub)}</small></span></a>`;
  }

  async function collect(current, admin) {
    const out = [];
    let alertsOpen = 0, signups = 0, corrections = 0, support = 0;
    const unavailable = {alerts: false, signups: false, corrections: false, support: false};
    try {
      const d = await api('/api/v1/monitoring/alerts?status=open&limit=8');
      alertsOpen = (d.counts && d.counts.open) || 0;
      for (const a of d.items || []) {
        out.push({ key: 'a:' + a.id, sev: a.severity, rank: SEV[a.severity] || 0, at: a.created_at,
          title: a.title, sub: `${(a.severity || '').toUpperCase()} · ${a.network} · ${fmtTime(a.created_at)}`,
          href: `?alert=${encodeURIComponent(a.id)}#watchlist` });
      }
    } catch (e) { unavailable.alerts = true; }
    if (!current()) return;
    try {
      const d = await api('/api/v1/labels/notifications?limit=8');
      corrections = d.count || 0;
      for (const n of d.items || []) {
        out.push({ key: 'l:' + n.id, noticeId: n.id, sev: 'low', rank: SEV.low, at: n.created_at,
          title: 'An intelligence label was withdrawn after review',
          sub: `A label appeared in prior AMLPro output. This does not establish analyst reliance. ${fmtTime(n.created_at)}`,
          href: '#labels' });
      }
    } catch (e) { unavailable.corrections = true; }
    if (!current()) return;
    try {  // S11.9.02: answers not read yet; for the Super Admin, requests waiting for an answer
      const d = await api('/api/v1/support/notices');
      for (const n of (d.answers || []).slice(0, 5)) {
        out.push({ key: 'u:' + n.id + ':' + n.answered_at, sev: 'info', rank: 0, at: n.answered_at, title: 'Support answered: ' + n.subject,
          sub: `${n.id} · ${fmtTime(n.answered_at)}`, href: '#accountSecurity' });
      }
      support = (Number(d.answer_count) || 0) + (admin ? Number(d.waiting) || 0 : 0);
      if (admin && d.waiting) {
        out.push({ key: 'w:' + d.waiting, sev: 'info', rank: 0, at: '', title: `${d.waiting} support request${d.waiting === 1 ? '' : 's'} waiting for an answer`,
          sub: 'From your organisation', href: '#control' });
      }
    } catch (e) { unavailable.support = true; }
    if (!current()) return;
    if (admin) {
      try {
        const d = await api('/api/v1/auth/signups');
        const pending = (d.items || []).filter(u => u.signup_status === 'pending');
        signups = pending.length;
        for (const u of pending.slice(0, 5)) {
          out.push({ key: 's:' + u.id, sev: 'info', rank: 0, at: u.created_at, title: `Sign-up request: ${u.display_name}`,
            sub: `${u.email} · waiting for approval`, href: '#userAdmin' });
        }
      } catch (e) { unavailable.signups = true; }
    }
    out.sort((x, y) => String(y.at || '').localeCompare(String(x.at || '')));
    return { out, total: alertsOpen + signups + corrections + support, alertsOpen, signups, corrections, unavailable };
  }

  function notificationBadgeState(total, unavailable) {
    const failed = !!(unavailable && (unavailable.alerts || unavailable.signups || unavailable.corrections || unavailable.support));
    const count = Number.isSafeInteger(total) && total > 0 ? total : 0;
    if (failed) return {text: '?', hidden: false, label: 'Notifications: one or more sources are unavailable; results may be incomplete'};
    return {text: count > 99 ? '99+' : String(count), hidden: count === 0,
      label: count ? 'Notifications: ' + count + ' need attention' : 'Notifications'};
  }

  function notificationListContent(out, parts, unavailable) {
    const failures = [];
    if (unavailable && unavailable.alerts) failures.push('Open alert notifications could not be loaded.');
    if (unavailable && unavailable.signups) failures.push('Pending sign-up requests could not be loaded.');
    if (unavailable && unavailable.corrections) failures.push('Label correction notices could not be loaded.');
    if (unavailable && unavailable.support) failures.push('Support answers could not be loaded.');
    if (out.length) return parts.join('') + out.map(item).join('') +
      (failures.length ? '<div class="notif-sum" role="status">' + failures.map(escapeHtml).join(' ') + '</div>' : '');
    if (failures.length) return '<div class="notif-empty" role="status">' + failures.map(escapeHtml).join(' ') +
      ' The notification list may be incomplete. Try again shortly.</div>';
    return '<div class="notif-empty" role="status">You are all caught up. New alerts appear here and, if enabled, by email.</div>';
  }

  function showToast(text, href) {
    const t = byId('notifToast');
    t.innerHTML = `<span>${escapeHtml(text)}</span><a href="${escapeHtml(href)}">View</a>`;
    t.classList.remove('hidden');
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.add('hidden'), 8000);
  }

  async function refresh() {
    if (!signedIn() || !signedInUser) return clearInbox();
    if (owner !== signedInUser) {
      clearInbox();
      owner = signedInUser;
      loop();
    }
    mount();
    const request = ++generation;
    const current = () => request === generation && signedIn() && owner === signedInUser;
    const result = await collect(current, owner.role === 'super_admin');
    if (!current()) return;
    const { out, total, alertsOpen, signups, corrections, unavailable } = result;
    const c = byId('notifCount');
    const badge = notificationBadgeState(total, unavailable);
    c.textContent = badge.text;
    c.classList.toggle('hidden', badge.hidden);
    byId('notifBell').setAttribute('aria-label', badge.label);
    const parts = [];
    if (alertsOpen) parts.push(`<div class="notif-sum">${alertsOpen} open alert${alertsOpen === 1 ? '' : 's'}${alertsOpen > 8 ? ' · latest 8 shown' : ''}</div>`);
    if (signups) parts.push(`<div class="notif-sum">${signups} sign-up request${signups === 1 ? '' : 's'} waiting</div>`);
    if (corrections) parts.push(`<div class="notif-sum">${corrections} reviewed intelligence label change${corrections === 1 ? '' : 's'}</div>`);
    byId('notifList').innerHTML = notificationListContent(out, parts, unavailable);
    const keys = new Set(out.map(n => n.key));
    if (seen) {
      const fresh = out.filter(n => !seen.has(n.key));
      if (fresh.length) showToast(fresh.length === 1 ? fresh[0].title : `${fresh.length} new notifications`, fresh[0].href);
    }
    seen = keys;
  }

  function loop() {
    clearInterval(timer);
    timer = setInterval(() => { if (document.visibilityState === 'visible') refresh(); }, 60000);
  }

  globalThis.amlNotifications = { refresh };
  document.addEventListener('DOMContentLoaded', () => {
    const shell = byId('appShell');
    if (!shell) return;
    new MutationObserver(() => refresh())
      .observe(shell, { attributes: true, attributeFilter: ['class'] });
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') refresh(); });
    if (signedIn()) refresh();
  });
})();
