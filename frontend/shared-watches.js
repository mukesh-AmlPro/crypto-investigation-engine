(function () {
  'use strict';
  // Shared team watchlists (S6.13.04): who can see my watched wallets, and the ones teammates share with me. View only.
  const URL_ = '/api/v1/monitoring/shares';
  const words = s => escapeHtml(String(s || '').replaceAll('_', ' '));
  function html(d) {
    const mine = d.shared_with.length ? '<ul style="margin:6px 0 0 18px">' + d.shared_with.map(m => `<li>${escapeHtml(m.name || m.email)} <span class="hint">${escapeHtml(m.email)}${m.active ? '' : ' · can no longer sign in'}</span> ` +
      `<button class="btn secondary" type="button" data-unshare="${escapeHtml(m.id)}">Stop sharing</button></li>`).join('') + '</ul>' : '<p class="hint">Only you can see your watched wallets.</p>';
    const theirs = d.shared_with_me.length ? table(['Wallet', 'Network', 'Shared by', 'Last checked', 'Unresolved alerts', 'Latest alerts'], d.shared_with_me.map(w => [
      `<span class="mono">${escapeHtml(w.address)}</span>`, escapeHtml(w.network), escapeHtml(w.owner_email),
      w.monitoring_on ? (w.last_checked_at ? escapeHtml(fmtTime(w.last_checked_at)) : 'not yet') : 'monitoring is off', escapeHtml(w.open_alerts),
      w.recent_alerts.map(a => `${words(a.alert_type)} (${words(a.severity)}, ${words(a.status)}) <span class="hint">${escapeHtml(fmtTime(a.created_at))}</span>`).join('<br>') || '—'])) +
      (d.more_available ? '<p class="hint">Only the first 500 wallets are listed.</p>' : '') + `<p class="hint">${escapeHtml(d.note)}</p>` : '<p class="hint">No teammate shares a watchlist with you.</p>';
    return '<h3>Your watchlist</h3>' + mine + '<form data-share class="formrow" style="margin-top:8px"><input class="field" type="email" required maxlength="254" name="email" placeholder="Teammate email" aria-label="Teammate email">' +
      '<button class="btn" type="submit">Share all my watched wallets</button></form><p class="hint">They can view every wallet you watch, including ones you add later. They cannot change anything.</p>' +
      '<div class="message error hidden" role="alert" data-msg></div><h3>Shared with you</h3>' + theirs;
  }
  async function load() {
    const box = $('swBody');
    if (!box) return;
    try { box.innerHTML = html(await api(URL_)); }
    catch (err) { box.innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>`; return; }
    const change = async (url, opt) => {
      try { await api(url, opt); await load(); }
      catch (err) { const m = box.querySelector('[data-msg]'); m.className = 'message error'; m.textContent = err.message; }
    };
    box.querySelector('[data-share]').onsubmit = ev => { ev.preventDefault(); return change(URL_, {method: 'POST', body: JSON.stringify({email: ev.target.elements.email.value.trim()})}); };
    box.querySelectorAll('[data-unshare]').forEach(b => { b.onclick = () => change(URL_ + '/' + encodeURIComponent(b.dataset.unshare), {method: 'DELETE'}); });
  }
  globalThis.sharedWatchesUi = {html, load};
}());
