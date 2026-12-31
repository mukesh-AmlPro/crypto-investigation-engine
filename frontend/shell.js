// AMLPro investigation workspace shell (master prompt section 8): collapsible sidebar, global search,
// workspace tabs for recently opened wallets / transactions / canvases, a transaction detail drawer,
// and a clear offline state. All controls call the real backend.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const store = {get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
                 set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} }};
  let tabs = [];

  // ---------------------------------------------------------------- sidebar
  function prepareNav() {
    document.querySelectorAll('.nav a').forEach(a => {
      if (a.querySelector('.tx')) return;
      const text = a.textContent.trim(), m = text.match(/^(\S+)\s+(.*)$/);
      if (!m) return;
      a.innerHTML = `<span class="ic">${e(m[1])}</span><span class="tx">${e(m[2])}</span>`;
      a.title = m[2];
    });
  }
  function setCollapsed(on, temporary) {
    document.body.classList.toggle('side-collapsed', on); if (!temporary) store.set('amlpro_side_collapsed', on);
    $('sideToggle').setAttribute('aria-expanded', String(!on)); $('sideToggle').title = on ? 'Expand sidebar' : 'Collapse sidebar';
  }

  // ---------------------------------------------------------------- workspace tabs
  function saveTabs() {
    if (!signedInUser?.id) return;
    const saved = {user: signedInUser.id, tenant: signedInUser.tenant_id, tabs};
    try { sessionStorage.setItem('amlpro_tabs', JSON.stringify(saved)); } catch {}
  }
  function restoreTabs() {
    tabs = [];
    try {
      const saved = JSON.parse(sessionStorage.getItem('amlpro_tabs'));
      if (signedInUser?.id && saved?.user === signedInUser.id && saved.tenant === signedInUser.tenant_id && Array.isArray(saved.tabs)) {
        tabs = saved.tabs.filter(t => t && ['wallet','tx','canvas'].includes(t.kind) &&
          typeof t.net === 'string' && typeof t.ref === 'string' && t.key === t.kind+'|'+t.net+'|'+t.ref).slice(0, 8);
      } else sessionStorage.removeItem('amlpro_tabs');
    } catch {}
    renderTabs();
  }
  function addTab(kind, net, ref) {
    if (!signedInUser?.id) return;
    const key = kind + '|' + net + '|' + ref;
    tabs = [{key, kind, net, ref}].concat(tabs.filter(t => t.key !== key)).slice(0, 8);
    saveTabs();
    renderTabs();
  }
  function renderTabs() {
    const icon = {wallet: '⌕', tx: '⇄', canvas: '◉'};
    $('wsTabs').innerHTML = tabs.map(t => `<span class="wstab" data-tab="${e(t.key)}" title="${e(netName(t.net) + ': ' + t.ref)}">${icon[t.kind] || '•'} ${e(short(t.ref))}` +
      `<small>${e(netName(t.net))}</small><button type="button" data-tabclose="${e(t.key)}" aria-label="Close tab">×</button></span>`).join('');
    $('wsTabs').classList.toggle('hidden', !tabs.length);
  }
  function openTab(t) {
    if (t.kind === 'wallet') investigateWallet(t.net, t.ref);
    else if (t.kind === 'tx') investigateTx(t.net, t.ref);
    else if (t.kind === 'canvas') openCanvas(t.net, t.ref, {focusIfPresent: true});
  }

  // ---------------------------------------------------------------- transaction drawer
  async function openDrawer(net, hash) {
    const d = $('txDrawer'); d.classList.add('open'); d.setAttribute('aria-hidden', 'false');
    d.innerHTML = `<div class="sectionhead"><div><h2 style="font-size:15px">Transaction</h2><small class="mono">${e(short(hash))} · ${e(netName(net))}</small></div><button class="btn secondary" type="button" data-dr="close" aria-label="Close">✕</button></div><p class="hint">Retrieving from the network's data source…</p>`;
    try {
      const t = await api(`/api/v1/intel/tx/${encodeURIComponent(net)}/${encodeURIComponent(hash)}`);
      d.innerHTML = `<div class="sectionhead"><div><h2 style="font-size:15px">Transaction</h2><small class="mono">${e(t.tx_hash)}</small></div><button class="btn secondary" type="button" data-dr="close" aria-label="Close">✕</button></div>` +
        `<p><span class="${txRiskClass(t.risk)}">${e(t.risk.headline || 'Risk: ' + t.risk.band)}</span> · ${e(t.status || 'status unknown')} · ${e(fmtTime(t.timestamp))}${t.block ? ' · block ' + e(t.block) : ''}</p>` +
        `<p class="hint">Fee ${e(t.fee ?? '—')} ${e(t.fee_asset || '')} · source ${e(t.source || '')}</p>` +
        table(['From', 'To', 'Amount'], (t.transfers || []).slice(0, 30).map(x => [addrLink(net, x.from_address), addrLink(net, x.to_address), e(`${x.amount} ${x.asset}`)])) +
        '<p class="hint mt">Parties</p>' + table(['Address', 'Sanctions', 'Labels'], (t.parties || []).slice(0, 30).map(p => [addrLink(net, p.address), `<span class="${sancClass(p.sanctions)}">${e(p.sanctions)}</span>`,
          e((p.labels || []).map(l => l.label).join(', ') || '—')])) +
        `<div class="formrow mt"><button class="btn" type="button" data-dr="full" data-net="${e(net)}" data-hash="${e(hash)}">Open full investigation</button>` +
        `<button class="btn secondary" type="button" data-dr="canvas" data-net="${e(net)}" data-hash="${e(hash)}">Open in canvas</button></div>`;
      addTab('tx', net, hash);
    } catch (err) {
      if (!signedInUser || !d.classList.contains('open')) return;
      d.querySelector('.hint')?.remove();
      d.insertAdjacentHTML('beforeend', `<div class="message error">${e(err.message)}</div>`);
    }
  }
  function closeDrawer() { const d = $('txDrawer'); d.classList.remove('open'); d.setAttribute('aria-hidden', 'true'); }

  // ---------------------------------------------------------------- offline
  function setOnline(on) { $('offlineBar').classList.toggle('hidden', on); }

  document.addEventListener('DOMContentLoaded', () => {
    // Insert shell elements.
    const top = document.querySelector('header.top');
    top.insertAdjacentHTML('afterbegin', '<button class="btn secondary" type="button" id="sideToggle" aria-label="Collapse sidebar" style="padding:8px 11px;margin-right:12px">☰</button>');
    top.querySelector('.topright').insertAdjacentHTML('afterbegin', '<form id="globalSearch" role="search"><input class="field" id="globalQ" placeholder="Search address or tx hash  ( / )" maxlength="160" autocomplete="off" aria-label="Global search"></form>');
    top.insertAdjacentHTML('afterend', '<details id="workspaceGuide"><summary id="workspaceGuideSummary" aria-controls="workspaceGuideContent">Workspace guide</summary><div id="workspaceGuideContent" role="region" aria-labelledby="workspaceGuideSummary"><div class="guide-columns"><section aria-label="Workspace guide"><ul><li>Use global search for a wallet address or transaction hash. Check the selected network before searching.</li><li>Open transaction details to review the source and observed transfer facts. Missing history is a data limitation, not proof that no activity occurred.</li><li>Use the ☾/☀ theme button to switch between light and dark themes.</li><li>Press / to focus global search, ? to list keyboard shortcuts, and g then a letter to open a page (for example g then w for wallet intelligence). Press Escape to close an open transaction drawer. Use Tab to move between controls and Enter or Space to activate them.</li><li>AMLPro is read-only. Do not enter private keys or seed phrases; the workspace does not sign or send transactions.</li></ul></section></div></div></details><div id="offlineBar" class="message error hidden" role="alert">You are offline. Results cannot be refreshed until the connection returns.</div><div id="wsTabs" class="hidden" aria-label="Open items"></div>');
    document.body.insertAdjacentHTML('beforeend', '<aside id="txDrawer" aria-hidden="true" aria-label="Transaction details"></aside>');
    const css = document.createElement('style');
    css.textContent = `header.top{align-items:center}header.top>div:nth-child(2){flex:1}#globalSearch .field{width:300px;padding:8px 11px}
.side .nav a{align-items:center}.side .nav a .ic{width:18px;text-align:center;flex:none}
body.side-collapsed .shell{grid-template-columns:68px 1fr}body.side-collapsed .side{padding:22px 10px}body.side-collapsed .nav a .tx,body.side-collapsed .subbrand,body.side-collapsed .navlabel,body.side-collapsed .sidefoot,body.side-collapsed .brand>:not(.mark){display:none}
body.side-collapsed .nav a{justify-content:center;padding:10px 0}
body.side-collapsed .brand{font-size:0;justify-content:center}body.side-collapsed .brand .mark{font-size:16px;flex:none}
#wsTabs{display:flex;gap:6px;flex-wrap:wrap;margin:-14px 0 16px}.wstab{display:inline-flex;align-items:center;gap:6px;background:#132238;border:1px solid var(--line);border-radius:9px;padding:5px 6px 5px 10px;font-size:12px;cursor:pointer}
.wstab small{color:var(--muted)}.wstab button{background:none;border:0;color:#8ea2bd;cursor:pointer;font-size:14px;padding:0 4px}.wstab:hover{border-color:#3c5a80}
#txDrawer{position:fixed;top:0;right:0;height:100vh;width:min(560px,96vw);background:#0c1a2c;border-left:1px solid var(--line);padding:18px;visibility:hidden;overflow:auto;transform:translateX(105%);transition:transform .18s ease;z-index:50}
#txDrawer.open{transform:none;visibility:visible;box-shadow:-20px 0 50px #0008}#offlineBar{margin:-10px 0 14px}
#workspaceGuide{margin:0 0 14px;padding:11px 14px;border:1px solid var(--line);border-radius:10px;background:var(--panel)}
#workspaceGuide summary{cursor:pointer;font-weight:700;line-height:1.5}#workspaceGuide summary:focus-visible{outline:3px solid var(--cyan);outline-offset:3px;border-radius:3px}
#workspaceGuideContent{padding-top:8px}#workspaceGuideContent h2{font-size:13px;margin:8px 0}#workspaceGuideContent ul{margin:0;padding-left:20px}#workspaceGuideContent li{margin:5px 0;line-height:1.55}
#workspaceGuide .guide-columns{display:grid;grid-template-columns:minmax(0,1fr);gap:16px}
@media(max-width:950px){#globalSearch .field{width:100%}body.side-collapsed .shell{grid-template-columns:minmax(0,1fr)}
.shell>.side{position:fixed!important;top:0;left:0;bottom:0;height:100vh!important;width:min(300px,86vw);z-index:80;overflow:auto!important;padding:22px 16px!important;gap:20px!important;transform:translateX(-105%);transition:transform .22s ease;visibility:hidden}
body.mobile-nav-open .shell>.side{transform:none;visibility:visible;box-shadow:20px 0 60px #000a}
.shell>.side .nav{display:flex;flex-direction:column;gap:2px;overflow:visible}.shell>.side .nav a{font-size:14px!important;padding:10px 12px}
#sideScrim{position:fixed;inset:0;background:#0009;z-index:79;opacity:0;pointer-events:none;transition:opacity .2s}
body.side-collapsed .shell>.side :is(.tx,.navlabel,.subbrand,.sidefoot){display:revert}body.side-collapsed .shell>.side .brand{font-size:19px;justify-content:flex-start}body.side-collapsed .shell>.side .nav a{justify-content:flex-start}
header.top{flex-direction:row!important;flex-wrap:wrap;align-items:center!important;gap:10px}header.top>#sideToggle{margin-right:0!important}header.top>div:nth-child(2){flex:1;min-width:0}header.top>div:nth-child(2) h1{font-size:20px;margin:0}header.top .topright{width:100%}
body.mobile-nav-open #sideScrim{opacity:1;pointer-events:auto}body.mobile-nav-open{overflow:hidden}}`;
    document.head.appendChild(css);
    prepareNav();
    setCollapsed(store.get('amlpro_side_collapsed', false));
    document.addEventListener('amlpro:workspace-ready', restoreTabs);
    document.addEventListener('amlpro:workspace-hidden', () => {
      tabs = [];
      renderTabs();
      closeDrawer();
      $('txDrawer').replaceChildren();
    });

    window.AMLProShell = {setSidebarCollapsed: on => setCollapsed(on, true)};
    // Phones and narrow tablets: the sidebar becomes a slide-in menu instead of a block above the page.
    const mobile = window.matchMedia('(max-width: 950px)');
    document.body.insertAdjacentHTML('beforeend', '<div id="sideScrim" aria-hidden="true"></div>');
    const setMobileOpen = on => {
      document.body.classList.toggle('mobile-nav-open', on);
      $('sideToggle').setAttribute('aria-expanded', String(on));
      $('sideToggle').textContent = on ? '✕' : '☰';
    };
    const syncMode = () => {
      if (mobile.matches) { document.body.classList.remove('side-collapsed'); $('sideToggle').setAttribute('aria-label', 'Open menu'); setMobileOpen(false); }
      else { setMobileOpen(false); $('sideToggle').setAttribute('aria-label', 'Collapse sidebar'); setCollapsed(store.get('amlpro_side_collapsed', false), true); }
    };
    if (mobile.addEventListener) mobile.addEventListener('change', syncMode);
    syncMode();
    $('skipToMain')?.addEventListener('click', () => $('mainContent').focus());  // a button, because addresses after # choose the page
    $('sideToggle').addEventListener('click', () => {
      if (mobile.matches) setMobileOpen(!document.body.classList.contains('mobile-nav-open'));
      else setCollapsed(!document.body.classList.contains('side-collapsed'));
    });
    $('sideScrim').addEventListener('click', () => setMobileOpen(false));
    document.querySelector('.side').addEventListener('click', ev => { if (mobile.matches && ev.target.closest('.nav a')) setMobileOpen(false); });
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && document.body.classList.contains('mobile-nav-open')) setMobileOpen(false); });
    $('globalSearch').addEventListener('submit', ev => {
      ev.preventDefault(); const q = $('globalQ').value.trim(); if (!q) return;
      location.hash = '#overview'; $('quickInput').value = q; $('quickForm').requestSubmit(); $('globalQ').value = '';
    });
    document.addEventListener('keydown', ev => {
      if (ev.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || '')) { ev.preventDefault(); $('globalQ').focus(); }
      if (ev.key === 'Escape' && $('txDrawer').classList.contains('open')) closeDrawer();
    });
    $('wsTabs').addEventListener('click', ev => {
      const c = ev.target.closest('[data-tabclose]');
      if (c) { tabs = tabs.filter(t => t.key !== c.dataset.tabclose); saveTabs(); return renderTabs(); }
      const t = ev.target.closest('[data-tab]'); if (t) { const tab = tabs.find(x => x.key === t.dataset.tab); if (tab) openTab(tab); }
    });
    // Transaction links open the drawer; Ctrl/Cmd+click opens the full transaction page.
    // Links marked data-tx-open="investigation" (Explorer block samples) go straight to the full page.
    document.addEventListener('click', ev => {
      const t = ev.target.closest('[data-tx]');
      if (!t || ev.ctrlKey || ev.metaKey || t.closest('#txDrawer') || t.dataset.txOpen === 'investigation') return;
      ev.preventDefault(); ev.stopPropagation(); openDrawer(t.dataset.net, t.dataset.tx);
    }, true);
    $('txDrawer').addEventListener('click', ev => {
      const b = ev.target.closest('[data-dr]'); if (!b) return;
      if (b.dataset.dr === 'close') return closeDrawer();
      closeDrawer();
      if (b.dataset.dr === 'full') investigateTx(b.dataset.net, b.dataset.hash);
      if (b.dataset.dr === 'canvas') openCanvasFromTx(b.dataset.net, b.dataset.hash);
    });
    window.addEventListener('offline', () => setOnline(false));
    window.addEventListener('online', () => setOnline(true));
    setOnline(navigator.onLine !== false);
    // Record workspace tabs for wallets and canvases opened from anywhere.
    const origWallet = investigateWallet;
    investigateWallet = async function (net, address) { const r = await origWallet(net, address); if (net && address) addTab('wallet', net, address); return r; };
    const origCanvas = openCanvas;
    openCanvas = async function (net, address, opts) { const r = await origCanvas(net, address, opts); if (FC.net && address) addTab('canvas', FC.net, address); return r; };
    const origTx = investigateTx;
    investigateTx = async function (net, hash) { const r = await origTx(net, hash); addTab('tx', net, hash); return r; };
  });
})();
