// AMLPro overview: greeting, example searches, recent cases / alerts / investigations and (for Super Admins) a
// platform-health checklist. Every figure comes from the user's own workspace or live server state.
'use strict';
(function () {
  const byId = id => document.getElementById(id);
  const esc = s => escapeHtml(String(s ?? ''));
  const ago = iso => {
    if (!iso) return '';
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return `${Math.round(s / 86400)} d ago`;
  };
  const empty = (text, href, cta) => `<div class="ov-empty">${esc(text)}${href ? ` <a href="${href}">${esc(cta)}</a>` : ''}</div>`;

  function greeting() {
    const h = new Date().getHours(), part = h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
    const who = (typeof signedInUser !== 'undefined' && signedInUser && (signedInUser.display_name || '').split(' ')[0]) || '';
    byId('ovGreeting').textContent = `${part}${who ? ', ' + who : ''} · ${new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}`;
  }

  function caseRows(items) {
    if (!items.length) return empty('No cases yet.', '#cases', 'Create one');
    return items.map(c => `<a class="ov-item" href="#cases" data-ov-case="${esc(c.id)}"><span class="ov-dot p-${esc(c.priority)}"></span>` +
      `<span class="ov-main"><strong>${esc(c.title)}</strong><small>${esc(c.id)} · ${esc(c.status)}${c.network ? ' · ' + esc(c.network) : ''}</small></span>` +
      `<span class="ov-time">${esc(ago(c.updated_at))}</span></a>`).join('');
  }

  function alertRows(items) {
    if (!items.length) return empty('No open alerts. Watched wallets are quiet.', '#watchlist', 'Watch an address');
    return items.map(a => `<a class="ov-item" href="#watchlist"><span class="ov-dot s-${esc(a.severity)}"></span>` +
      `<span class="ov-main"><strong>${esc(a.title)}</strong><small>${esc(a.network)} · ${esc(short(a.address))}</small></span>` +
      `<span class="ov-time">${esc(ago(a.created_at))}</span></a>`).join('');
  }

  function invRows(items) {
    if (!items.length) return empty('Nothing saved yet. Save a canvas or trace to come back to it.', '#flow', 'Open the canvas');
    return items.slice(0, 5).map(i => `<a class="ov-item" href="#investigations"><span class="ov-dot p-medium"></span>` +
      `<span class="ov-main"><strong>${esc(i.title)}</strong><small>${esc(i.network || '')}${i.address ? ' · ' + esc(short(i.address)) : ''}</small></span>` +
      `<span class="ov-time">${esc(ago(i.updated_at || i.created_at))}</span></a>`).join('');
  }

  function healthRows(h) {
    const row = (ok, title, detail, href) => `<a class="ov-item" href="${href}"><span class="ov-check ${ok === true ? 'ok' : ok === false ? 'bad' : 'warn'}">${ok === true ? '✓' : ok === false ? '!' : '•'}</span>` +
      `<span class="ov-main"><strong>${esc(title)}</strong><small>${esc(detail)}</small></span></a>`;
    return [
      row(!!h.sanc.last_successful_update && !h.sanc.stale, 'Sanctions data', h.sanc.last_successful_update ? `${h.sanc.active_addresses} OFAC addresses · published ${h.sanc.last_successful_update.publish_date || '?'}${h.sanc.stale ? ' · stale' : ''}` : 'Not loaded — refreshes automatically', '#sanctions'),
      row(!!h.opts.email_code, 'Email delivery', h.opts.email_code ? 'Sign-in codes, reset links and alerts can be emailed' : 'Not set up — sign-in codes and reset links cannot be sent', '#accountSecurity'),
      row(!!(h.mfa && h.mfa.enabled), 'Your MFA', h.mfa && h.mfa.enabled ? `On · ${h.mfa.recovery_codes_remaining} recovery codes left` : 'Off — turn it on in Account security', '#accountSecurity'),
      row(h.pending ? null : true, 'Sign-up requests', h.pending ? `${h.pending} waiting for your approval` : 'None waiting', '#userAdmin'),
      row(h.live >= h.total - 2 ? true : null, 'Network sources', `${h.live} of ${h.total} networks verified LIVE`, '#networks'),
    ].join('');
  }

  // The "OFAC-listed address" example uses an address that is on the current dataset (listings change: Tornado Cash
  // was delisted in 2025), so the demo always shows a real match.
  async function sanctionedExample() {
    const chip = byId('ovSanctionedChip'); if (!chip || chip.dataset.ovExample) return;
    try {
      const d = await api('/api/v1/intel/sanctions/changes?limit=100');
      const hit = (d.items || []).find(x => x.change === 'added' && /^0x[0-9a-fA-F]{40}$/.test(x.address || ''));
      if (hit) { chip.dataset.ovExample = hit.address; chip.title = `${hit.entity_name || 'OFAC SDN'} · ${hit.address}`; chip.classList.remove('hidden'); }
    } catch (e) { /* the chip stays hidden */ }
  }

  // Compliance hotspots: newest OFAC-listed entities and reviewed incident addresses, each with its source.
  const HOT_CLASS = c => (/^Sanctioned/.test(c) ? 'sanc' : 'rep');
  function hotspotHtml(items) {
    if (!items.length) return '';
    return '<div class="ov-hot-head"><b>Compliance hotspots</b><small>Newest OFAC listings and reviewed incident reports. Click to investigate.</small></div>' +
      '<div class="ov-hot-row">' + items.map(i => `<button type="button" class="ov-hot" data-ov-example="${esc(i.address)}" ` +
        `title="${esc(i.source)} · ${esc(i.network)} · ${esc(i.address)}"><span class="ov-hot-tag ${HOT_CLASS(i.category)}">${esc(i.category)}</span>` +
        `<span class="ov-hot-name">${esc(i.name)}</span></button>`).join('') + '</div>';
  }
  async function hotspots() {
    const box = byId('ovHotspots'); if (!box || box.dataset.loaded) return;
    try {
      const d = await api('/api/v1/intel/hotspots?limit=8');
      box.innerHTML = hotspotHtml(d.items || []);
      box.dataset.loaded = '1';
    } catch (e) { box.innerHTML = ''; }
  }

  async function load() {
    greeting();
    sanctionedExample();
    hotspots();
    const get = p => api(p).catch(() => null);
    const [cases, alerts, inv] = await Promise.all([get('/api/v1/cases?limit=5'), get('/api/v1/monitoring/alerts?status=open&limit=5'), get('/api/v1/workspace/investigations')]);
    byId('ovCases').innerHTML = cases ? caseRows(cases.items || []) : empty('Cases could not be loaded.');
    byId('ovAlerts').innerHTML = alerts ? alertRows(alerts.items || []) : empty('Alerts could not be loaded.');
    byId('ovInv').innerHTML = inv ? invRows(inv.items || []) : empty('Investigations could not be loaded.');
    const isAdmin = typeof signedInUser !== 'undefined' && signedInUser && signedInUser.role === 'super_admin';
    byId('ovHealthCard').classList.toggle('hidden', !isAdmin);
    if (isAdmin) {
      const [sanc, opts, mfa, signups, chains] = await Promise.all([get('/api/v1/intel/sanctions/status'), get('/api/v1/auth/options'),
        get('/api/v1/auth/mfa/status'), get('/api/v1/auth/signups'), get('/api/v1/chains')]);
      byId('ovHealth').innerHTML = healthRows({
        sanc: sanc || {}, opts: opts || {}, mfa, pending: ((signups && signups.items) || []).filter(u => u.signup_status === 'pending').length,
        live: chains ? chains.networks.filter(n => n.runtime_status === 'LIVE').length : 0, total: chains ? chains.count : 0 });
    }
    // Stat cards open the page they summarise.
    [['statNetworks', '#networks'], ['statSanctions', '#sanctions'], ['statAlerts', '#watchlist'], ['statInv', '#investigations']].forEach(([id, href]) => {
      const card = byId(id) && byId(id).closest('.card');
      if (card && !card.dataset.ovLink) { card.dataset.ovLink = href; card.classList.add('ov-stat'); card.tabIndex = 0; card.setAttribute('role', 'link'); }
    });
    const sc = byId('statSanctions') && byId('statSanctions').closest('.card');
    if (sc && byId('statSanctionsNote')) sc.classList.toggle('ov-warn', /Not loaded|STALE/.test(byId('statSanctions').textContent + byId('statSanctionsNote').textContent));
  }

  globalThis.overviewUx = { caseRows, alertRows, invRows, healthRows, ago, hotspotHtml };

  document.addEventListener('DOMContentLoaded', () => {
    const page = document.querySelector('section.page[data-page="overview"]');
    if (!page || !byId('ovPanels')) return;
    let busy = false;
    const maybe = () => {
      const shell = byId('appShell');
      if (busy || !page.classList.contains('active') || (shell && shell.classList.contains('hidden'))) return;
      busy = true; load().finally(() => { busy = false; });
    };
    new MutationObserver(maybe).observe(page, { attributes: true, attributeFilter: ['class'] });
    if (byId('appShell')) new MutationObserver(maybe).observe(byId('appShell'), { attributes: true, attributeFilter: ['class'] });
    setTimeout(maybe, 1200);
    page.addEventListener('click', e => {
      const ex = e.target.closest('[data-ov-example]');
      if (ex) { byId('quickInput').value = ex.dataset.ovExample; byId('quickForm').requestSubmit(); return; }
      const card = e.target.closest('.ov-stat'); if (card) location.hash = card.dataset.ovLink;
      const c = e.target.closest('[data-ov-case]');
      if (c && typeof openCase === 'function') { e.preventDefault(); location.hash = '#cases'; setTimeout(() => openCase(c.dataset.ovCase), 300); }
    });
    page.addEventListener('keydown', e => { const card = e.target.closest('.ov-stat'); if (card && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); location.hash = card.dataset.ovLink; } });
  });
})();
