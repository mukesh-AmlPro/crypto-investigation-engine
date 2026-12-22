// AMLPro public website: network status, feature list, investigate entry.
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));


  // ---------------------------------------------------------------- network coverage (real registry + last real check)
  const reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const stClass = s => s === 'LIVE' ? 'LIVE' : s === 'PARTIAL' ? 'PARTIAL' : s === 'NOT CHECKED' ? 'NC' : 'BAD';
  // Layer-2 networks share ETH as their gas symbol; show a short network code instead so each icon is distinct.
  const L2 = {'arbitrum-one': 'ARB', optimism: 'OP', scroll: 'SCR', 'zksync-era': 'ZK', unichain: 'UNI', ink: 'INK', soneium: 'SON',
    worldchain: 'WLD', 'manta-pacific': 'MNTA', boba: 'BOBA', shape: 'SHP'};
  const chainCode = n => L2[n.id] || String(n.symbol || n.name || '').slice(0, 4);
  let nets = [], contractByNetwork = Object.create(null), contractState = 'loading', networkFilter = '';
  function countTo(key, value) {
    document.querySelectorAll(`[data-count="${key}"]`).forEach(el => {
      if (reduced) { el.textContent = value; return; }
      const t0 = performance.now(), dur = 1100;
      const step = now => { const t = Math.min(1, (now - t0) / dur); el.textContent = Math.round(value * (1 - Math.pow(1 - t, 3))); if (t < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }
  // Customer-facing status names (the API keeps its technical values).
  const STATUS = {LIVE: 'Operational', PARTIAL: 'Limited', 'NOT CHECKED': 'Supported'};
  const statusName = s => STATUS[s] || 'Maintenance';
  const capabilitySummary = n => window.AMLProNetworkCapabilities
    ? window.AMLProNetworkCapabilities.cardSummary(n)
    : (Array.isArray(n.capabilities) ? n.capabilities.join(' · ') : 'Capability metadata unavailable');
  const contractSummary = n => window.AMLProNetworkCapabilities
    ? window.AMLProNetworkCapabilities.cardContractSummary(contractByNetwork[n.id], contractState)
    : 'Structural contract evidence unavailable';
  function indexContractResult(result) {
    if (result?.evidence_kind !== 'adapter_contract' || result?.verification !== 'runtime_structural_inspection' ||
        !Array.isArray(result.networks) || !Number.isInteger(result.registered_network_count)) return null;
    return Object.fromEntries(result.networks.filter(row => row && typeof row.network === 'string').map(row => [row.network, row]));
  }
  function renderNets(filter) {
    networkFilter = filter || '';
    const fam = n => String(n.family || '').toUpperCase();
    const list = nets.filter(n => !filter || (filter === 'NONEVM' ? !['EVM', 'UTXO'].includes(fam(n)) : fam(n) === filter));
    $('netGrid').innerHTML = list.length ? list.map(n => `<div class="panel net"><div class="top"><span class="chainico">${esc(chainCode(n))}</span>` +
      `<div class="nm"><h4>${esc(n.name)}</h4><span class="sym">${esc(n.symbol)} · ${esc(n.family || '')}</span></div>` +
      `<span class="st ${stClass(n.live_status)}">${esc(statusName(n.live_status))}</span></div>` +
      `<small class="sym network-capability-summary">Adapter declaration: ${esc(capabilitySummary(n))}</small>` +
      `<small class="sym network-contract-summary">Adapter contract: ${esc(contractSummary(n))}</small></div>`).join('')
      : '<div class="muted">No networks in this group right now.</div>';
  }
  fetch('/api/v1/public/networks', {credentials: 'omit'}).then(r => r.json()).then(d => {
    nets = d.items || [];
    $('netStatement').textContent = d.statement || '';
    const live = nets.filter(n => n.live_status === 'LIVE').length, partial = nets.filter(n => n.live_status === 'PARTIAL').length;
    countTo('netTotal', nets.length); countTo('netLive', live); countTo('netPartial', partial); countTo('netOther', nets.length - live - partial);
    countTo('netFamilies', new Set(nets.map(n => String(n.family || '').toUpperCase()).filter(Boolean)).size);
    renderNets(networkFilter);
    const row = $('chainRow');
    if (row) {
      const icons = nets.map(n => `<span class="chainico"><b>${esc(chainCode(n))}</b><em>${esc(n.name)}</em></span>`).join('');
      row.innerHTML = icons + icons.replace(/class="chainico"/g, 'class="chainico" aria-hidden="true"');
    }
    fetch('/api/v1/chains/capability-contracts', {credentials: 'omit'})
      .then(response => { if (!response.ok) throw new Error('Contract endpoint unavailable'); return response.json(); })
      .then(result => {
        const indexed = indexContractResult(result);
        if (!indexed) throw new Error('Contract response unavailable');
        contractByNetwork = indexed; contractState = 'available'; renderNets(networkFilter);
      }).catch(() => { contractByNetwork = Object.create(null); contractState = 'unavailable'; renderNets(networkFilter); });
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


  // ---------------------------------------------------------------- 3D tilt cards (desktop pointers only)
  if (!reduced && matchMedia('(hover: hover) and (pointer: fine)').matches) {
    document.querySelectorAll('.mod, .sols > *, .pillars > *, .fgrid > .card, .rcshot, .netgrid').forEach(el => {
      if (el.classList.contains('netgrid')) return;
      el.classList.add('tilt3d');
      el.addEventListener('pointermove', e => {
        const r = el.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
        el.style.setProperty('--rx', ((0.5 - y) * 9).toFixed(2) + 'deg');
        el.style.setProperty('--ry', ((x - 0.5) * 11).toFixed(2) + 'deg');
        el.style.setProperty('--gx', (x * 100).toFixed(1) + '%'); el.style.setProperty('--gy', (y * 100).toFixed(1) + '%');
      });
      el.addEventListener('pointerleave', () => { el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg'); });
    });
  }
})();

// Decorative chains only. Redraw on input or resize, with no idle animation.
(function blockchainBackground() {
  const hero = document.querySelector('#home.h3sec');
  if (!hero) return;
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  canvas.id = 'constellation';
  canvas.setAttribute('aria-hidden', 'true');
  canvas.style.transition = 'none';
  hero.prepend(canvas);
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let pointer = null, frame = null;

  function draw() {
    frame = null;
    const { width, height, left, top } = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const scale = Math.min(window.devicePixelRatio || 1, 2, 4096 / Math.max(width, height));
    const w = Math.round(width * scale), h = Math.round(height * scale);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.strokeStyle = '#f2b544';
    for (let row = 0; row * 120 < height; row++) {
      let previous;
      for (let i = 0; i * 108 < width + 108; i++) {
        const x = i * 108 - (row % 2) * 54;
        const y = row * 120 + 60 + 32 * Math.sin(i * 1.7 + row * 2);
        const glow = pointer ? Math.max(0, 1 - Math.hypot(pointer.x - left - x, pointer.y - top - y) / 180) : 0;
        ctx.globalAlpha = 0.09 + glow * 0.32;
        if (previous) {
          ctx.beginPath();
          ctx.moveTo(x - 103, previous);
          ctx.lineTo(x - 5, y);
          ctx.stroke();
        }
        ctx.strokeRect(x - 5, y - 5, 10, 10);
        previous = y;
      }
    }
    canvas.classList.add('ready');
  }

  function schedule() {
    if (frame === null) frame = requestAnimationFrame(draw);
  }
  function reset() {
    pointer = null;
    schedule();
  }
  hero.addEventListener('pointermove', event => {
    if (motion.matches || event.pointerType === 'touch') return;
    pointer = { x: event.clientX, y: event.clientY };
    schedule();
  }, { passive: true });
  hero.addEventListener('pointerleave', reset);
  hero.addEventListener('pointercancel', reset);
  motion.addEventListener('change', reset);
  if (window.ResizeObserver) new ResizeObserver(reset).observe(hero);
  else window.addEventListener('resize', reset);
  draw();
})();
