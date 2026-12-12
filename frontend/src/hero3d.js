// AMLPro hero scene (home page and sign-in panel): a slowly turning dotted globe with chain hubs and glowing
// fund flows arcing between them. Red flows are flagged funds, green ones end at exchanges, gold ones are ordinary.
// Decorative and illustrative only: nothing here is live blockchain data, and the page says so.
// Performance: one render loop, paused off-screen and in hidden tabs, pixel ratio capped, fewer points on small
// screens, a still frame for prefers-reduced-motion, and a CSS fallback when WebGL is unavailable.
import * as THREE from 'three';

const GOLD = 0xffa63d, RED = 0xff3b5c, GREEN = 0x2ee59d, DOT = 0x8a6a4c;

function supported() {
  try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch (e) { return false; }
}

function toVec(lat, lon, r) {
  const la = lat * Math.PI / 180, lo = lon * Math.PI / 180;
  return new THREE.Vector3(r * Math.cos(la) * Math.sin(lo), r * Math.sin(la), r * Math.cos(la) * Math.cos(lo));
}

function glowTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const g = c.getContext('2d'), grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grd.addColorStop(0, 'rgba(255,255,255,1)'); grd.addColorStop(0.25, 'rgba(255,255,255,.55)'); grd.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = grd; g.fillRect(0, 0, 64, 64);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

export function mount(host, opts = {}) {
  if (!host || host.dataset.hero3d) return null;
  host.dataset.hero3d = '1';
  if (!supported()) { host.classList.add('h3d-fallback'); return null; }
  const small = Math.min(screen.width, innerWidth) < 760;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const R = 1;

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, small ? 1.5 : 2));
  renderer.setClearColor(0x000000, 0);
  host.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 50);
  camera.position.set(0, 0.25, opts.distance || 3.6);
  const world = new THREE.Group(); world.rotation.x = 0.35; scene.add(world);
  const tex = glowTexture();

  // Dotted sphere (Fibonacci lattice), brighter on land when the land mask is present.
  const land = (window.AMLPRO_LAND || '').split(',').map(Number);
  const landSet = new Set();
  for (let i = 0; i + 1 < land.length; i += 2) landSet.add(Math.round(land[i] / 30) + ':' + Math.round(land[i + 1] / 30));
  const N = small ? 2600 : 5200, pos = [], col = [];
  const cLand = new THREE.Color(DOT).multiplyScalar(1.6), cSea = new THREE.Color(0x2a2018);
  for (let i = 0; i < N; i++) {
    const y = 1 - (i / (N - 1)) * 2, rr = Math.sqrt(1 - y * y), th = i * 2.399963229728653;
    const p = new THREE.Vector3(Math.cos(th) * rr, y, Math.sin(th) * rr).multiplyScalar(R);
    const lat = Math.asin(y) * 180 / Math.PI, lon = Math.atan2(p.x, p.z) * 180 / Math.PI;
    const isLand = landSet.size ? landSet.has(Math.round(lat * 10 / 30) + ':' + Math.round(lon * 10 / 30)) : Math.random() < 0.3;
    if (!isLand && Math.random() < 0.55) continue;
    pos.push(p.x, p.y, p.z); const c = isLand ? cLand : cSea; col.push(c.r, c.g, c.b);
  }
  const dots = new THREE.BufferGeometry();
  dots.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  dots.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  world.add(new THREE.Points(dots, new THREE.PointsMaterial({ size: small ? 0.016 : 0.012, vertexColors: true, transparent: true, opacity: 0.95, depthWrite: false })));

  // Atmosphere: a soft rim glow behind the globe.
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color: GOLD, transparent: true, opacity: 0.16, depthWrite: false, blending: THREE.AdditiveBlending }));
  halo.scale.set(2.7, 2.7, 1); halo.renderOrder = -2; scene.add(halo);
  const core = new THREE.Mesh(new THREE.SphereGeometry(R * 0.985, 64, 64), new THREE.MeshBasicMaterial({ color: 0x090605 }));
  core.renderOrder = -1; world.add(core);  // opaque: hides the far side so the globe reads as solid

  // Hubs (illustrative financial centres) and arcs between them.
  const HUBS = [[40.7, -74], [51.5, -0.1], [1.35, 103.8], [25.2, 55.3], [19.1, 72.9], [22.3, 114.2], [50.1, 8.7], [-23.5, -46.6],
    [35.7, 139.7], [37.6, 127], [-33.9, 151.2], [6.5, 3.4], [43.7, -79.4], [34, -118.2], [-26.2, 28], [55.8, 37.6]];
  const hubs = HUBS.map(([la, lo]) => toVec(la, lo, R * 1.005));
  hubs.forEach(h => {
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color: GOLD, transparent: true, opacity: 0.9, depthWrite: false, blending: THREE.AdditiveBlending }));
    s.position.copy(h); s.scale.setScalar(0.07); world.add(s);
  });
  const flows = [];
  const pairs = small ? 14 : 26;
  for (let k = 0; k < pairs; k++) {
    const a = hubs[(k * 5) % hubs.length], b = hubs[(k * 7 + 3) % hubs.length];
    if (a === b || a.distanceTo(b) > 1.5 || a.distanceTo(b) < 0.35) continue;  // skip near-antipodal and tiny arcs
    const kind = k % 5 === 0 ? RED : k % 3 === 0 ? GREEN : GOLD;
    const mid = a.clone().add(b).multiplyScalar(0.5); const lift = 1 + a.distanceTo(b) * 0.45;
    const curve = new THREE.QuadraticBezierCurve3(a, mid.normalize().multiplyScalar(R * lift), b);
    const pts = curve.getPoints(80);
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),
      new THREE.LineBasicMaterial({ color: kind, transparent: true, opacity: 0.28, blending: THREE.AdditiveBlending, depthWrite: false }));
    world.add(line);
    const pulses = [];
    for (let j = 0; j < 3; j++) {
      const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color: kind, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
      s.scale.setScalar(kind === RED ? 0.085 : 0.065); world.add(s); pulses.push(s);
    }
    flows.push({ curve, pulses, speed: 0.06 + (k % 4) * 0.018, offset: k * 0.13 });
  }

  // Sparse star field for depth.
  const sp = [];
  for (let i = 0; i < (small ? 300 : 700); i++) {
    const v = new THREE.Vector3().randomDirection().multiplyScalar(6 + Math.random() * 10); sp.push(v.x, v.y, v.z);
  }
  const stars = new THREE.BufferGeometry(); stars.setAttribute('position', new THREE.Float32BufferAttribute(sp, 3));
  scene.add(new THREE.Points(stars, new THREE.PointsMaterial({ size: 0.02, color: 0x6b5848, transparent: true, opacity: 0.7, depthWrite: false })));

  // Pointer parallax (desktop only).
  let tx = 0, ty = 0, cx = 0, cy = 0;
  if (!small) host.addEventListener('pointermove', e => {
    const r = host.getBoundingClientRect(); tx = ((e.clientX - r.left) / r.width - 0.5) * 0.5; ty = ((e.clientY - r.top) / r.height - 0.5) * 0.3;
  });

  function resize() {
    const w = host.clientWidth || 1, h = host.clientHeight || 1;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(host); resize();

  let visible = true, last = performance.now(), t = 0;
  new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible) tick(); }).observe(host);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
  let pending = false;
  function frame(now) {
    pending = false;
    const dt = Math.min(0.05, (now - last) / 1000); last = now; t += dt;
    world.rotation.y += dt * 0.07;
    cx += (tx - cx) * 0.05; cy += (ty - cy) * 0.05;
    world.rotation.z = -cx * 0.3; camera.position.y = 0.25 - cy; camera.lookAt(0, 0, 0);
    for (const f of flows) f.pulses.forEach((s, j) => {
      const u = ((t * f.speed + f.offset + j / 3) % 1); s.position.copy(f.curve.getPoint(u));
      s.material.opacity = Math.sin(u * Math.PI);
    });
    renderer.render(scene, camera);
    if (!reduced) tick();
  }
  function tick() { if (!pending && visible && !document.hidden) { pending = true; requestAnimationFrame(frame); } }
  host.classList.add('h3d-ready');
  if (host.closest('.h3sec')) document.body.classList.add('has-h3');
  tick();
  return { renderer };
}

document.querySelectorAll('[data-hero3d]').forEach(el => mount(el, { distance: Number(el.dataset.distance) || undefined }));
