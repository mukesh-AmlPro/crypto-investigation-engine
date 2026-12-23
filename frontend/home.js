// AMLPro public website: network status, feature list, investigate entry.
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));


  // ---------------------------------------------------------------- network coverage (real registry + last real check)
  const reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const stClass = s => s === 'LIVE' ? 'LIVE' : s === 'PARTIAL' || s === 'DEGRADED' ? 'PARTIAL' : s === 'NOT CHECKED' ? 'NC' : 'BAD';
  let nets = [], networkFilter = '', showAll = false;
  function countTo(key, value) {
    document.querySelectorAll(`[data-count="${key}"]`).forEach(el => {
      if (reduced) { el.textContent = value; return; }
      const t0 = performance.now(), dur = 1100;
      const step = now => { const t = Math.min(1, (now - t0) / dur); el.textContent = Math.round(value * (1 - Math.pow(1 - t, 3))); if (t < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }
  // Customer-facing status names (the API keeps its technical values).
  const STATUS = {LIVE: 'Operational', PARTIAL: 'Limited', 'NOT CHECKED': 'Not checked yet', DEGRADED: 'Degraded'};
  const statusName = s => STATUS[s] || 'Maintenance';
  const FIRST = 10;  // rows shown before "Show all"
  const day = v => { const d = new Date(v); return v && !isNaN(d) ? d.toLocaleString([], {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'}) : '—'; };
  const checkCell = v => `<td><span class="ck ${v === 'passed' ? 'passed' : v === 'partial' ? 'partial' : !v || v === 'not supported' ? '' : 'fail'}">${esc(v ? v[0].toUpperCase() + v.slice(1) : 'Not checked yet')}</span></td>`;
  function netRow(n) {
    const c = n.checks || {};
    return `<tr><th scope="row">${esc(n.name)}<small>${esc(n.symbol)} · ${esc(n.family || '')}</small></th><td><span class="st ${stClass(n.live_status)}">${esc(statusName(n.live_status))}</span></td>` +
      checkCell(c.balance) + checkCell(c.history) + `<td>${esc(day(n.checked_at))}</td></tr>`;
  }
  function renderNets(filter) {
    networkFilter = filter || '';
    const fam = n => String(n.family || '').toUpperCase(), find = $('netFind').value.trim().toLowerCase();
    const list = nets.filter(n => (!filter || (filter === 'NONEVM' ? !['EVM', 'UTXO'].includes(fam(n)) : fam(n) === filter)) &&
      (!find || `${n.name} ${n.symbol} ${n.id}`.toLowerCase().includes(find)));
    const shown = showAll || find ? list : list.slice(0, FIRST);
    $('netGrid').innerHTML = list.length ? `<div class="scrollx" tabindex="0" role="region" aria-label="Network coverage, scrollable"><table><thead><tr><th scope="col">Network</th><th scope="col">Source status</th><th scope="col">Balance</th><th scope="col">Wallet history</th><th scope="col">Last check</th></tr></thead><tbody>${shown.map(netRow).join('')}</tbody></table></div>`
      : '<p class="muted">No network matches.</p>';
    const more = $('netMore'); more.hidden = !!find || list.length <= FIRST;
    more.textContent = showAll ? 'Show fewer' : `Show all ${list.length} networks`;
  }
  fetch('/api/v1/public/networks', {credentials: 'omit'}).then(r => { if (!r.ok) throw new Error('unavailable'); return r.json(); }).then(d => {
    nets = d.items || [];
    $('netStatement').textContent = d.statement || '';
    countTo('netTotal', nets.length);
    renderNets(networkFilter);
  }).catch(() => { $('netGrid').innerHTML = '<p class="muted">Network status is unavailable right now.</p>'; });
  document.querySelectorAll('.nf').forEach(b => b.addEventListener('click', () => {
    document.querySelectorAll('.nf').forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', String(x === b)); }); renderNets(b.dataset.f);
  }));
  $('netFind').addEventListener('input', () => renderNets(networkFilter));
  $('netMore').addEventListener('click', () => { showAll = !showAll; renderNets(networkFilter); });

  // ---------------------------------------------------------------- data coverage: stored, asked live and research-only stay separate
  const num = v => Number.isFinite(v) ? v.toLocaleString() : 'Not available yet';
  const link = (url, text) => /^https:\/\//.test(url || '') ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>` : esc(text);
  const dataRow = r => `<tr><th scope="row">${link(r.url, r.name)}<small>${esc(r.use || r.side)}</small></th><td class="num">${esc(num(r.records))}</td><td>${esc(r.unit)}${Number.isFinite(r.unique_addresses) ? `<small>${num(r.unique_addresses)} different addresses</small>` : ''}</td><td>${esc(r.updated ? new Date(r.updated).toLocaleDateString([], {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'}) : r.id === 'labels' ? 'Per record' : '—')}</td><td>${esc(r.licence)}</td></tr>`;
  const dataTable = (rows, name) => `<div class="scrollx" tabindex="0" role="region" aria-label="${name}, scrollable"><table><thead><tr><th scope="col">Source</th><th scope="col" class="num">Records</th><th scope="col">What is counted</th><th scope="col">Updated</th><th scope="col">Licence</th></tr></thead><tbody>${rows.map(dataRow).join('')}</tbody></table></div>`;
  fetch('/api/v1/public/data-coverage', {credentials: 'omit'}).then(r => { if (!r.ok) throw new Error('unavailable'); return r.json(); }).then(d => {
    $('dataCover').innerHTML = `<div class="dc"><div><h3>Stored in AMLPro</h3><p>${esc(d.notes.join(' '))}</p>${dataTable(d.stored, 'Stored records')}</div>` +
      `<div><h3>Asked at the moment of a search</h3><p>Nothing is imported from these sources in advance.</p><ul class="livelist">${d.live.map(s => `<li>${link(s.terms, s.name)}<span class="${s.status === 'asked live' ? 'on' : ''}">${esc(s.status[0].toUpperCase() + s.status.slice(1))}</span></li>`).join('')}</ul></div>` +
      `<div><h3>Research only</h3><p>Observations from published studies, kept apart from labels and risk scores.</p>${dataTable(d.research, 'Research records')}</div></div>`;
  }).catch(() => { $('dataCover').innerHTML = '<p class="muted">Current figures are unavailable. The full source register below is always available.</p>'; });

  // ---------------------------------------------------------------- navigation, reveals
  const header = $('top'), navBtn = $('navBtn'), nav = $('mainNav');
  const onScroll = () => header.classList.toggle('scrolled', scrollY > 20); onScroll();
  window.addEventListener('scroll', onScroll, {passive: true});
  navBtn.addEventListener('click', () => { const open = nav.classList.toggle('open'); navBtn.setAttribute('aria-expanded', String(open)); navBtn.textContent = open ? '✕' : '☰'; });
  nav.addEventListener('click', e => { if (e.target.closest('a')) { nav.classList.remove('open'); navBtn.setAttribute('aria-expanded', 'false'); navBtn.textContent = '☰'; } });
  const mega = $('mega');
  document.addEventListener('click', e => { if (mega.open && !mega.contains(e.target)) mega.open = false; });
  mega.addEventListener('click', e => { if (e.target.closest('a')) mega.open = false; });
  mega.addEventListener('keydown', e => { if (e.key === 'Escape' && mega.open) { mega.open = false; mega.querySelector('summary').focus(); } });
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
    ctx.strokeStyle = '#d9ad5b';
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
