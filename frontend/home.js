// AMLPro public website: network status, feature list, investigate entry and the public scam report form.
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const SCAM_TYPES = ['investment / pig-butchering', 'phishing / wallet drainer', 'fake exchange or app', 'impersonation', 'romance',
                      'ransomware / extortion', 'address poisoning', 'rug pull', 'other'];

  $('rType').innerHTML += SCAM_TYPES.map(t => `<option>${esc(t)}</option>`).join('');

  // ---------------------------------------------------------------- network coverage (real registry + last real check)
  const reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const CAP = {validate: 'Address check', balance: 'Balance', history: 'History', transaction: 'Transactions', tokens: 'Tokens', labels: 'Labels'};
  const stClass = s => s === 'LIVE' ? 'LIVE' : s === 'PARTIAL' ? 'PARTIAL' : s === 'NOT CHECKED' ? 'NC' : 'BAD';
  let nets = [];
  function countTo(key, value) {
    document.querySelectorAll(`[data-count="${key}"]`).forEach(el => {
      if (reduced) { el.textContent = value; return; }
      const t0 = performance.now(), dur = 1100;
      const step = now => { const t = Math.min(1, (now - t0) / dur); el.textContent = Math.round(value * (1 - Math.pow(1 - t, 3))); if (t < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }
  function renderNets(filter) {
    const list = nets.filter(n => !filter || (filter === 'OTHER' ? !['LIVE', 'PARTIAL'].includes(n.live_status) : n.live_status === filter));
    $('netGrid').innerHTML = list.length ? list.map(n => `<div class="panel net"><div class="top"><div><h4>${esc(n.name)}</h4><span class="sym">${esc(n.symbol)} · ${esc(n.family || '')}</span></div>` +
      `<span class="st ${stClass(n.live_status)}">${esc(n.live_status === 'NOT CHECKED' ? 'SUPPORTED' : n.live_status)}</span></div>` +
      `<div class="caps">${(n.capabilities || []).map(c => `<span class="cap">${esc(CAP[c] || c)}</span>`).join('')}</div>` +
      `<div class="meta">${n.checked_at ? 'Checked ' + esc(new Date(n.checked_at).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'})) : ''}` +
      `${n.implementation === 'PARTIAL' ? ' · limited by design' : ''}${n.limitations ? '<br>' + esc(n.limitations) : ''}</div></div>`).join('')
      : '<div class="muted">No networks in this group right now.</div>';
  }
  fetch('/api/v1/public/networks', {credentials: 'omit'}).then(r => r.json()).then(d => {
    nets = d.items || [];
    $('netStatement').textContent = d.statement || '';
    const live = nets.filter(n => n.live_status === 'LIVE').length, partial = nets.filter(n => n.live_status === 'PARTIAL').length;
    countTo('netTotal', nets.length); countTo('netLive', live); countTo('netPartial', partial); countTo('netOther', nets.length - live - partial);
    renderNets('');
    // Layer-2 networks share ETH as their gas symbol; show a short network code instead so each icon is distinct.
    const L2 = {'arbitrum-one': 'ARB', optimism: 'OP', scroll: 'SCR', 'zksync-era': 'ZK', unichain: 'UNI', ink: 'INK', soneium: 'SON',
      worldchain: 'WLD', 'manta-pacific': 'MNTA', boba: 'BOBA', shape: 'SHP'};
    const chainCode = n => L2[n.id] || String(n.symbol || n.name || '').slice(0, 4);
    const row = $('chainRow');
    if (row) row.innerHTML = nets.slice(0, 16).map(n => `<span class="chainico" title="${esc(n.name)}"><b>${esc(chainCode(n))}</b></span>`).join('') +
      (nets.length > 16 ? `<span class="chainico more">+${nets.length - 16}</span>` : '');
    $('rNet').innerHTML += nets.map(n => `<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('');
  }).catch(() => { $('netGrid').innerHTML = '<div class="muted">Network status is unavailable right now.</div>'; });
  document.querySelectorAll('.nf').forEach(b => b.addEventListener('click', () => {
    document.querySelectorAll('.nf').forEach(x => x.classList.toggle('on', x === b)); renderNets(b.dataset.f);
  }));

  // ---------------------------------------------------------------- navigation, reveals
  const header = $('top'), navBtn = $('navBtn'), nav = $('mainNav');
  const onScroll = () => header.classList.toggle('scrolled', scrollY > 20); onScroll();
  window.addEventListener('scroll', onScroll, {passive: true});
  navBtn.addEventListener('click', () => { const open = nav.classList.toggle('open'); navBtn.setAttribute('aria-expanded', String(open)); navBtn.textContent = open ? '✕' : '☰'; });
  nav.addEventListener('click', e => { if (e.target.closest('a')) { nav.classList.remove('open'); navBtn.setAttribute('aria-expanded', 'false'); navBtn.textContent = '☰'; } });
  const reveals = document.querySelectorAll('.reveal');
  if (reduced || !('IntersectionObserver' in window)) reveals.forEach(el => el.classList.add('shown'));
  else { const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('shown'); io.unobserve(e.target); } }), {rootMargin: '0px 0px -8% 0px'}); reveals.forEach(el => io.observe(el)); }

  $('searchForm').addEventListener('submit', ev => {
    ev.preventDefault();
    const q = $('q').value.trim();
    if (!q) return;
    try { sessionStorage.setItem('amlpro_pending_search', q); } catch {}
    location.href = '/dashboard/#overview';
  });

  $('reportForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const msg = $('reportMsg'), btn = ev.submitter;
    btn.disabled = true;
    try {
      const r = await fetch('/api/v1/public/scam-reports', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({network: $('rNet').value, address: $('rAddr').value.trim(), tx_hash: $('rTx').value.trim(), scam_type: $('rType').value,
          description: $('rDesc').value, evidence_urls: $('rEvidence').value, amount_lost: $('rAmount').value, contact: $('rContact').value, website: $('rWebsite').value})});
      const d = await r.json().catch(() => ({}));
      msg.hidden = false;
      if (r.ok) {
        msg.className = 'msg ok';
        msg.textContent = `Report received. Reference ${d.reference}. ${d.message || ''}`;
        $('reportForm').reset();
      } else {
        msg.className = 'msg err';
        const det = d.detail;
        msg.textContent = typeof det === 'string' ? det : Array.isArray(det) ? det.map(x => x.msg).join('; ') : 'The report could not be sent.';
      }
    } catch { msg.hidden = false; msg.className = 'msg err'; msg.textContent = 'Could not reach AMLPro. Please try again.'; }
    finally { btn.disabled = false; }
  });
})();
