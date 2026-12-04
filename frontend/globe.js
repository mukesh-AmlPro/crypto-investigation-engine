// AMLPro hero globe: a lightweight 3D dotted Earth drawn on a 2D canvas (no WebGL library, CSP-friendly).
// Decorative and illustrative only: the arcs and nodes are not live blockchain data. The page says so.
// Performance: one requestAnimationFrame loop, paused when off-screen or the tab is hidden, device-pixel-ratio
// capped, fewer points on small screens, and a single still frame for prefers-reduced-motion.
'use strict';
(function () {
  const canvas = document.getElementById('globe');
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext('2d');
  const reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const small = Math.min(screen.width, innerWidth) < 760;
  const D2R = Math.PI / 180;

  // ---------------------------------------------------------------- geometry
  const raw = (window.AMLPRO_LAND || '').split(',').map(Number), land = [];
  for (let i = 0; i + 1 < raw.length; i += small ? 4 : 2) land.push(toVec(raw[i] / 10, raw[i + 1] / 10));
  function toVec(lat, lon) { const la = lat * D2R, lo = lon * D2R; return [Math.cos(la) * Math.sin(lo), Math.sin(la), Math.cos(la) * Math.cos(lo)]; }
  // Generic hub positions (illustrative network nodes, not data).
  const HUBS = [[40.7, -74], [51.5, -0.1], [1.35, 103.8], [25.2, 55.3], [19.1, 72.9], [22.3, 114.2], [50.1, 8.7], [-23.5, -46.6],
                [6.5, 3.4], [-33.9, 151.2], [35.7, 139.7], [43.7, -79.4], [47.4, 8.5], [37.6, 127], [-26.2, 28], [34, -118.2], [55.8, 37.6], [-1.3, 36.8]]
    .map(([a, b]) => ({v: toVec(a, b), pulse: Math.random() * 6.28}));
  const particles = Array.from({length: small ? 60 : 140}, () => {
    const u = Math.random() * 2 - 1, t = Math.random() * 6.28, r = 1.12 + Math.random() * 0.45, s = Math.sqrt(1 - u * u);
    return {v: [s * Math.cos(t) * r, u * r, s * Math.sin(t) * r], sp: (Math.random() * 0.4 + 0.15) * (Math.random() < .5 ? -1 : 1), sz: Math.random() * 1.3 + 0.4};
  });
  const arcs = [];
  function slerp(a, b, t) {
    const d = Math.min(1, Math.max(-1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])), w = Math.acos(d);
    if (w < 1e-4) return a.slice();
    const s1 = Math.sin((1 - t) * w) / Math.sin(w), s2 = Math.sin(t * w) / Math.sin(w);
    return [a[0] * s1 + b[0] * s2, a[1] * s1 + b[1] * s2, a[2] * s1 + b[2] * s2];
  }
  function spawnArc() {
    const i = Math.floor(Math.random() * HUBS.length); let j = Math.floor(Math.random() * HUBS.length); if (j === i) j = (j + 1) % HUBS.length;
    const a = HUBS[i].v, b = HUBS[j].v, cross = Math.random() < 0.3, pts = [];
    const dist = Math.acos(Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]));
    for (let k = 0; k <= 48; k++) { const t = k / 48, p = slerp(a, b, t), h = 1 + Math.sin(t * Math.PI) * (0.04 + dist * 0.07); pts.push([p[0] * h, p[1] * h, p[2] * h]); }
    arcs.push({pts, t: 0, speed: 0.0045 + Math.random() * 0.004, cross, to: j});
  }

  // ---------------------------------------------------------------- view
  let W = 0, H = 0, R = 0, cx = 0, cy = 0, dpr = 1, rotY = -0.6, tilt = 0.32, mx = 0, my = 0, pmx = 0, pmy = 0, intro = reduced ? 1 : 0;
  function resize() {
    const r = canvas.getBoundingClientRect(); dpr = Math.min(window.devicePixelRatio || 1, small ? 1.5 : 1.75);
    W = r.width; H = r.height; canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); R = Math.min(W, H) * 0.4; cx = W / 2; cy = H / 2;
  }
  function project(v) {
    const cY = Math.cos(rotY), sY = Math.sin(rotY), x1 = v[0] * cY + v[2] * sY, z1 = -v[0] * sY + v[2] * cY;
    const t = tilt + pmy * 0.12, cX = Math.cos(t), sX = Math.sin(t), y2 = v[1] * cX - z1 * sX, z2 = v[1] * sX + z1 * cX;
    const k = 3.2 / (3.2 - z2), s = R * k * (0.86 + 0.14 * ease(intro));
    return [cx + pmx * 14 + x1 * s, cy + pmy * 10 - y2 * s, z2];
  }
  const ease = t => 1 - Math.pow(1 - Math.min(1, t), 3);

  // ---------------------------------------------------------------- draw
  function draw(dt) {
    ctx.clearRect(0, 0, W, H);
    const a = ease(intro); ctx.globalAlpha = a;
    // atmosphere and body
    const halo = ctx.createRadialGradient(cx, cy, R * 0.85, cx, cy, R * 1.45);
    halo.addColorStop(0, 'rgba(57,198,216,.22)'); halo.addColorStop(.35, 'rgba(80,120,255,.08)'); halo.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(cx + pmx * 14, cy + pmy * 10, R * 1.45, 0, 6.29); ctx.fill();
    const body = ctx.createRadialGradient(cx - R * .35, cy - R * .4, R * .1, cx, cy, R * 1.02);
    body.addColorStop(0, '#11294a'); body.addColorStop(.7, '#081428'); body.addColorStop(1, '#050b18');
    ctx.fillStyle = body; ctx.beginPath(); ctx.arc(cx + pmx * 14, cy + pmy * 10, R * (0.86 + 0.14 * a) * 1.0, 0, 6.29); ctx.fill();
    ctx.strokeStyle = 'rgba(114,156,255,.28)'; ctx.lineWidth = 1; ctx.stroke();
    // particles behind
    drawParticles(false, dt);
    // land dots (front brighter, back faint)
    for (const v of land) {
      const p = project(v); if (p[2] < -0.15) continue;
      const lit = Math.max(0, p[2]); ctx.fillStyle = p[2] < 0 ? 'rgba(80,120,180,.12)' : `rgba(${110 + lit * 60 | 0},${190 + lit * 40 | 0},${235},${0.25 + lit * 0.6})`;
      const s = 0.7 + lit * 0.9; ctx.fillRect(p[0] - s / 2, p[1] - s / 2, s, s);
    }
    // arcs
    for (let i = arcs.length - 1; i >= 0; i--) {
      const arc = arcs[i]; arc.t += arc.speed * dt;
      const head = Math.min(1, arc.t), tail = Math.max(0, arc.t - 0.45), n = arc.pts.length - 1;
      const col = arc.cross ? '179,140,255' : '57,198,216';
      ctx.lineWidth = 1.4; let prev = null;
      for (let k = Math.floor(tail * n); k <= Math.floor(head * n); k++) {
        const p = project(arc.pts[k]); if (prev && p[2] > -0.05 && prev[2] > -0.05) {
          const f = (k / n - tail) / Math.max(0.01, head - tail); ctx.strokeStyle = `rgba(${col},${0.15 + f * 0.75})`;
          ctx.beginPath(); ctx.moveTo(prev[0], prev[1]); ctx.lineTo(p[0], p[1]); ctx.stroke(); }
        prev = p;
      }
      if (arc.t <= 1) { const p = project(arc.pts[Math.floor(head * n)]); if (p[2] > -0.05) glow(p[0], p[1], 3.2, col); }
      if (arc.t > 1.45) { HUBS[arc.to].pulse = 0; arcs.splice(i, 1); }
    }
    // nodes
    for (const h of HUBS) {
      h.pulse += 0.03 * dt; const p = project(h.v); if (p[2] < 0) continue;
      const r = 2.2 + p[2] * 1.6; glow(p[0], p[1], r, '61,213,152');
      const ring = (h.pulse % 3.2) / 3.2; ctx.strokeStyle = `rgba(61,213,152,${0.5 * (1 - ring)})`; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(p[0], p[1], r + ring * 14, 0, 6.29); ctx.stroke();
    }
    drawParticles(true, dt);
    // rim light
    const rim = ctx.createRadialGradient(cx, cy, R * 0.92, cx, cy, R * 1.04);
    rim.addColorStop(0, 'rgba(0,0,0,0)'); rim.addColorStop(.75, 'rgba(57,198,216,.16)'); rim.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = rim; ctx.beginPath(); ctx.arc(cx + pmx * 14, cy + pmy * 10, R * 1.04, 0, 6.29); ctx.fill();
    ctx.globalAlpha = 1;
  }
  function drawParticles(front, dt) {
    for (const q of particles) {
      if (front) { const c = Math.cos(q.sp * 0.004 * dt), s = Math.sin(q.sp * 0.004 * dt), x = q.v[0] * c - q.v[2] * s; q.v[2] = q.v[0] * s + q.v[2] * c; q.v[0] = x; }
      const p = project(q.v); if ((p[2] >= 0) !== front) continue;
      ctx.fillStyle = `rgba(150,200,255,${front ? 0.55 : 0.18})`; ctx.beginPath(); ctx.arc(p[0], p[1], q.sz, 0, 6.29); ctx.fill();
    }
  }
  function glow(x, y, r, col) {
    const g = ctx.createRadialGradient(x, y, 0, x, y, r * 4); g.addColorStop(0, `rgba(${col},.9)`); g.addColorStop(.25, `rgba(${col},.35)`); g.addColorStop(1, `rgba(${col},0)`);
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, r * 4, 0, 6.29); ctx.fill();
    ctx.fillStyle = '#eafcff'; ctx.beginPath(); ctx.arc(x, y, r * 0.55, 0, 6.29); ctx.fill();
  }

  // ---------------------------------------------------------------- loop
  let raf = 0, last = 0, visible = true, spawnClock = 0;
  function frame(ts) {
    raf = 0; const dt = Math.min(3, last ? (ts - last) / 16.67 : 1); last = ts;
    intro = Math.min(1, intro + 0.012 * dt); rotY += 0.0016 * dt;
    pmx += (mx - pmx) * 0.05 * dt; pmy += (my - pmy) * 0.05 * dt;
    spawnClock += dt; if (spawnClock > (small ? 34 : 20) && arcs.length < (small ? 5 : 10)) { spawnArc(); spawnClock = 0; }
    draw(dt); schedule();
  }
  function schedule() { if (!raf && visible && !document.hidden && !reduced) raf = requestAnimationFrame(frame); }
  function stop() { if (raf) cancelAnimationFrame(raf); raf = 0; last = 0; }

  resize();
  if (reduced) { for (let i = 0; i < 6; i++) { spawnArc(); arcs[i].t = 0.4 + i * 0.08; } draw(0); canvas.classList.add('ready'); return; }
  for (let i = 0; i < 3; i++) spawnArc();
  new IntersectionObserver(es => { visible = es[0].isIntersecting; visible ? schedule() : stop(); }).observe(canvas);
  document.addEventListener('visibilitychange', () => document.hidden ? stop() : schedule());
  let rt = 0; window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => { resize(); if (reduced) draw(0); }, 150); });
  if (!small) window.addEventListener('pointermove', e => { mx = (e.clientX / innerWidth - 0.5) * 2; my = (e.clientY / innerHeight - 0.5) * 2; }, {passive: true});
  canvas.classList.add('ready'); schedule();
})();
