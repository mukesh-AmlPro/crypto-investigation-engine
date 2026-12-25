// Homepage hero: an illustrative fund flow drawn as SVG. The page already contains the finished 2D drawing, so it works without this
// script. The script adds a 3D view, rotation, zoom, moving dots and the evidence text. Original code, no library, no network request.
'use strict';
(function (root) {
  const CX = 320, CY = 215, UNIT = 31;
  // One point of the case in 3D, turned by yaw and pitch and drawn with perspective.
  function project([x, y, z], view) {
    const cy = Math.cos(view.yaw), sy = Math.sin(view.yaw), cp = Math.cos(view.pitch), sp = Math.sin(view.pitch);
    const x1 = x * cy + z * sy, z1 = z * cy - x * sy, y1 = y * cp - z1 * sp, z2 = z1 * cp + y * sp;
    const k = view.flat ? 1 : 26 / (26 - z2);
    return {x: CX + x1 * UNIT * k * view.zoom, y: CY - y1 * UNIT * k * view.zoom, k: k * Math.sqrt(view.zoom), z: z2};
  }
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const start = flat => flat ? {flat: true, yaw: 0, pitch: 0, zoom: 1} : {flat: false, yaw: -0.45, pitch: 0.16, zoom: 1};
  // S12.17.02: the dots do not move by themselves on a small screen, with data saving on, or on a weak device. The drawing stays, and Play starts them.
  const quiet = d => Boolean(d.small || d.saveData || (d.memory && d.memory <= 2) || (d.cores && d.cores <= 2) || (d.battery && !d.battery.charging && d.battery.level <= 0.2));
  root.amlproHeroFlow = {project, start, quiet};

  const box = typeof document !== 'undefined' && document.getElementById('heroFlow');
  if (!box) return;
  const NS = 'http://www.w3.org/2000/svg', svg = box.querySelector('.hf-svg'), info = document.getElementById('hfInfo');
  const nodes = [...box.querySelectorAll('.hf-n')].map(el => ({el, id: el.dataset.id, p: el.dataset.p.split(',').map(Number)}));
  const edges = [...box.querySelectorAll('.hf-e')].map((el, i) => ({el, text: box.querySelectorAll('.hf-a')[i], from: el.dataset.from, to: el.dataset.to}));
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const button = name => box.querySelector(`[data-hf="${name}"]`);
  const small = matchMedia('(max-width: 700px)');
  const device = {small: small.matches, saveData: navigator.connection?.saveData, memory: navigator.deviceMemory, cores: navigator.hardwareConcurrency, battery: null};
  let chosen = false;  // the visitor pressed Play or Pause; nothing changes that again
  let view = start(true), paused = quiet(device), visible = true, frame = null, time = 0, last = 0;

  const dots = edges.filter(e => !e.el.classList.contains('gap')).flatMap((e, i) => [0, 0.5].map(offset => {
    const c = document.createElementNS(NS, 'circle');
    c.setAttribute('class', 'hf-p'); c.setAttribute('r', '3.2');
    box.querySelector('.hf-parts').append(c);
    return {c, e, offset: offset + i * 0.13};
  }));

  function draw() {
    const at = {};
    for (const n of nodes) {
      const q = at[n.id] = project(n.p, view);
      n.el.setAttribute('transform', `translate(${q.x.toFixed(1)} ${q.y.toFixed(1)}) scale(${clamp(q.k, 0.7, 1.5).toFixed(3)})`);
    }
    for (const e of edges) {
      const a = at[e.from], b = at[e.to], mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2 - 14;
      e.curve = [a, {x: mx, y: my}, b];
      e.el.setAttribute('d', `M${a.x.toFixed(1)} ${a.y.toFixed(1)}Q${mx.toFixed(1)} ${my.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`);
      // Beside a steep line, above a flat one, so an amount never covers a point's name.
      const steep = Math.abs(b.y - a.y) > Math.abs(b.x - a.x) * 0.6;
      e.text.setAttribute('x', (mx + (steep ? (b.y < a.y ? -42 : 42) : 0)).toFixed(1)); e.text.setAttribute('y', (my + (steep ? 10 : -6)).toFixed(1));
    }
    for (const d of dots) {
      const t = (time * 0.16 + d.offset) % 1, [a, m, b] = d.e.curve, u = 1 - t;
      d.c.setAttribute('cx', (u * u * a.x + 2 * u * t * m.x + t * t * b.x).toFixed(1));
      d.c.setAttribute('cy', (u * u * a.y + 2 * u * t * m.y + t * t * b.y).toFixed(1));
    }
  }
  function tick(now) {
    time += Math.min(0.05, (now - last) / 1000); last = now;
    draw(); frame = requestAnimationFrame(tick);
  }
  function sync() {
    const still = motion.matches;
    button('pause').hidden = still;
    box.querySelector('.hf-parts').style.display = still ? 'none' : '';
    const run = visible && !paused && !still && !document.hidden;
    if (run && frame === null) { last = performance.now(); frame = requestAnimationFrame(tick); }
    if (!run && frame !== null) { cancelAnimationFrame(frame); frame = null; }
    draw();
  }
  function setView(flat) {
    view = start(flat); box.classList.toggle('is3d', !flat);
    button('2d').setAttribute('aria-pressed', String(flat)); button('3d').setAttribute('aria-pressed', String(!flat));
    draw();
  }
  const turn = by => { if (view.flat) setView(false); view.yaw = clamp(view.yaw + by, -1.25, 1.25); draw(); };
  const zoom = by => { view.zoom = clamp(view.zoom * by, 0.7, 1.7); draw(); };
  const actions = {'2d': () => setView(true), '3d': () => setView(false), left: () => turn(-0.3), right: () => turn(0.3), in: () => zoom(1.2), out: () => zoom(1 / 1.2),
    reset: () => setView(view.flat),
    pause: () => { chosen = true; hold(!paused); }};
  function hold(on) { paused = on; button('pause').textContent = on ? 'Play' : 'Pause'; button('pause').setAttribute('aria-pressed', String(on)); sync(); }
  const settle = () => { if (!chosen) hold(quiet(device)); };
  box.querySelectorAll('[data-hf]').forEach(b => b.addEventListener('click', () => actions[b.dataset.hf]()));

  function select(n) {
    nodes.forEach(o => o.el.setAttribute('aria-pressed', String(o === n)));
    info.querySelector('.hf-tag').textContent = n.el.dataset.tag;
    info.querySelector('b').textContent = n.el.dataset.title;
    info.querySelector('p').textContent = n.el.dataset.text;
  }
  for (const n of nodes) {
    n.el.addEventListener('click', () => select(n));
    n.el.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse' && !drag) select(n); });
    n.el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(n); } });
  }
  let drag = null;
  svg.addEventListener('pointerdown', e => { if (!view.flat) drag = {x: e.clientX, y: e.clientY, yaw: view.yaw, pitch: view.pitch}; });
  window.addEventListener('pointermove', e => {
    if (!drag) return;
    view.yaw = clamp(drag.yaw + (e.clientX - drag.x) * 0.006, -1.25, 1.25);
    if (e.pointerType === 'mouse') view.pitch = clamp(drag.pitch + (e.clientY - drag.y) * 0.005, -0.7, 0.8);
    draw();
  }, {passive: true});
  for (const end of ['pointerup', 'pointercancel']) window.addEventListener(end, () => { drag = null; });
  motion.addEventListener('change', sync); small.addEventListener('change', () => { device.small = small.matches; settle(); });
  navigator.getBattery?.().then(b => { device.battery = b; settle(); for (const e of ['levelchange', 'chargingchange']) b.addEventListener(e, settle); }, () => {});
  document.addEventListener('visibilitychange', sync);
  if ('IntersectionObserver' in window) new IntersectionObserver(es => { visible = es[es.length - 1].isIntersecting; sync(); }).observe(box);
  hold(paused);
}(typeof window !== 'undefined' ? window : globalThis));
