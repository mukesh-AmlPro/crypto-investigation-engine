// Public pages: operator line in the footer and a one-line cookie notice.
// Operator details come from deployment settings (GET /api/v1/public/site-info); nothing is hard-coded.
// The notice is informational (only strictly necessary cookies exist); hiding it is remembered in localStorage.
'use strict';
(function () {
  const KEY = 'amlpro_cookie_notice_seen';
  function text(tag, value, cls) { const el = document.createElement(tag); el.textContent = value; if (cls) el.className = cls; return el; }

  function operatorLine(info) {
    const parts = [];
    if (info.operator_name) parts.push(info.operator_name);
    if (info.operator_address) parts.push(info.operator_address);
    if (info.contact_email) parts.push(info.contact_email);
    return parts.length ? parts.join(' · ') : '';
  }

  function footer() {
    const boxes = [];
    document.querySelectorAll('footer').forEach(f => {
      if (f.querySelector('.site-op')) return;
      const listed = !!f.querySelector('.fgrid');  // the public footer has its own links; only the operator line is added
      const box = document.createElement('div');
      box.className = 'site-op';
      box.style.cssText = 'max-width:1240px;margin:10px auto 0;padding:0 28px 18px;box-sizing:border-box;font-size:12.5px;line-height:1.6';
      (listed ? [] : [
        ['/dashboard/methodology.html', 'Methodology'],
        ['/dashboard/data-sources.html', 'Data sources'],
        ['/dashboard/limitations.html', 'Limitations'],
        ['/legal#privacy', 'Privacy'],
        ['/legal#terms', 'Terms'],
        ['/legal#refunds', 'Refunds'],
        ['/legal#cookies', 'Cookies'],
        ['/legal#grievance', 'Grievance officer']
      ]).forEach(([href, label], i) => {
        if (i) box.appendChild(document.createTextNode(' · '));
        const a = text('a', label);
        a.href = href;
        box.appendChild(a);
      });
      f.appendChild(box);
      boxes.push([box, listed]);
    });
    return boxes;
  }

  function notice() {
    let seen = false;
    try { seen = localStorage.getItem(KEY) === '1'; } catch (e) { seen = false; }
    if (seen || document.getElementById('cookieNotice')) return;
    const bar = document.createElement('div');
    bar.id = 'cookieNotice';
    bar.setAttribute('role', 'region');
    bar.setAttribute('aria-label', 'Cookie notice');
    bar.style.cssText = 'position:fixed;left:16px;right:16px;bottom:16px;z-index:50;max-width:640px;margin:0 auto;display:flex;gap:12px;align-items:center;' +
      'padding:12px 14px;border-radius:12px;background:#1d1a16f2;color:#f3ede4;border:1px solid #ffffff24;box-shadow:0 10px 30px #0006;font:13.5px/1.5 Inter,system-ui,sans-serif';
    const msg = text('span', 'We use only strictly necessary cookies to keep you signed in and protect forms. No tracking or advertising cookies. ');
    const more = text('a', 'Learn more'); more.href = '/legal#cookies'; more.style.color = '#f2b544';
    msg.appendChild(more);
    const ok = text('button', 'OK');
    ok.type = 'button';
    ok.style.cssText = 'flex:none;border:0;border-radius:8px;padding:8px 14px;font-weight:700;background:#f2b544;color:#1c1003;cursor:pointer';
    ok.addEventListener('click', () => { try { localStorage.setItem(KEY, '1'); } catch (e) { /* private mode */ } bar.remove(); room(0); });
    bar.append(msg, ok);
    document.body.appendChild(bar);
    // Keep space free under the page, so the notice never hides the control that has keyboard focus.
    const room = px => { document.documentElement.style.scrollPaddingBottom = px ? px + 'px' : ''; document.body.style.paddingBottom = px ? px + 'px' : ''; };
    room(bar.offsetHeight + 28);
    // Firefox does not scroll a focused control that is already inside the window, even when the notice covers it
    // (scroll-padding only counts when it has to scroll), so move the page up by the part that is covered (WCAG 2.4.11).
    // WebKit scrolls the control into view only after the focus event (and after the frame callbacks), so the check is made
    // again in the next frame, after the first scroll that follows the focus, and 80 ms later.
    const lift = target => {
      if (!bar.isConnected || !target || bar.contains(target) || !target.getBoundingClientRect || document.activeElement !== target) return;
      const r = target.getBoundingClientRect(), n = bar.getBoundingClientRect();
      const covered = r.bottom > n.top && r.top < n.bottom && r.right > n.left && r.left < n.right;
      if (covered) window.scrollBy({top: Math.ceil(r.bottom - n.top) + 12, behavior: 'instant'});
    };
    document.addEventListener('focusin', event => {
      lift(event.target);
      const later = () => lift(event.target);
      if (typeof requestAnimationFrame === 'function') requestAnimationFrame(later);
      window.addEventListener('scroll', later, {once: true, passive: true});
      setTimeout(() => { window.removeEventListener('scroll', later); later(); }, 80);
    });
  }

  function start() {
    const boxes = footer();
    notice();
    fetch('/api/v1/public/site-info', {credentials: 'omit', headers: {Accept: 'application/json'}})
      .then(r => (r.ok ? r.json() : {})).catch(() => ({})).then(info => {
        const op = operatorLine(info || {});
        if (op) boxes.forEach(([box, listed]) => box.prepend(text('span', op), document.createTextNode(listed ? '' : ' \u00b7 ')));
      });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  globalThis.siteFooterUx = {operatorLine};
}());
