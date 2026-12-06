// AMLPro interactive 3D/4D fund-flow canvas for the public home page.
// Illustrative demo trace (approval phishing), NOT live data: the page labels it so.
// Source file; the served bundle is frontend/fundflow3d.bundle.js (build: scripts/build_frontend.sh).
import {
  AdditiveBlending, BufferAttribute, BufferGeometry, CanvasTexture, Color, DoubleSide, Group, IcosahedronGeometry,
  Line, LineBasicMaterial, LineDashedMaterial, Mesh, MeshBasicMaterial, MeshStandardMaterial, PerspectiveCamera,
  PlaneGeometry, AmbientLight, PointLight, Points, PointsMaterial, QuadraticBezierCurve3, Raycaster, RingGeometry, Scene,
  SphereGeometry, Sprite, SpriteMaterial, TorusGeometry, TubeGeometry, Vector2, Vector3, WebGLRenderer, GridHelper,
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

const C = { cyan: 0xf2b544, red: 0xff2a5f, amber: 0xf59e0b, violet: 0x8b5cf6, green: 0x34d399, white: 0xdbe6f5 };
const HEX = v => '#' + v.toString(16).padStart(6, '0');

// ------------------------------------------------------------------ demo case (illustrative)
const NODES = [
  { id: 'victim', role: 'Victim wallet', addr: '0x8a3f…41c2', chain: 'Ethereum', col: C.cyan, risk: null, bal: '0.04 ETH', pos: [-9, 0, 0],
    note: 'Granted an unlimited token approval to a look-alike contract, then lost 2.50 ETH.',
    evidence: ['Approval granted to an unlabelled spender (log index 211)', 'Outgoing 2.50 ETH within 4 minutes of the approval'] },
  { id: 'drainer', role: 'Drainer', addr: '0x51f0…9b07', chain: 'Ethereum', col: C.red, risk: { score: 72, level: 'HIGH' }, bal: '0.00 ETH', pos: [-4.5, 1.2, -1],
    note: 'Receives from many victims and forwards within minutes: a typical approval-drainer pattern.',
    factors: [['Direct exposure to an OFAC-listed address', '+35', 'r'], ['Funds sent to a mixer contract', '+20', 'a'], ['Peel-chain pattern over 4 hops', '+12', 'a'], ['No exchange deposit found', '+5', 'b']],
    calls: [['CALL', 'Drainer.multicall', '(transferFrom × 3)'], ['CALL', 'WETH.withdraw', '2.48 WETH']] },
  { id: 'mixer', role: 'Mixer · Tornado Cash 0.1 ETH pool', addr: '0x12d6…b8fc', chain: 'Ethereum', col: C.violet, risk: null, bal: 'pool', pos: [-4.5, 4.2, 2.5],
    note: 'Official Tornado Cash pool address from the tornado-cli repository. A mixer flag is not a sanctions designation.',
    calls: [['CALL', 'TornadoCash.deposit', '(commitment)']], attribution: 'OFFICIAL CONTRACT' },
  { id: 'peel', role: 'Intermediate · peel chain', addr: '0xc70e…2e18', chain: 'Ethereum', col: C.white, risk: null, bal: '0.01 ETH', pos: [0, -0.6, 0.8],
    note: 'Splits the balance into a large hop and a small change output, repeated four times.',
    calls: [['CALL', 'UniversalRouter.execute', '(V3_SWAP_EXACT_IN)'], ['CALL', 'UniswapV3Pool.swap', 'factory verified on-chain']] },
  { id: 'bridge', role: 'Bridge · Ethereum → Arbitrum', addr: '0x8315…ef1a', chain: 'Ethereum ⇄ Arbitrum', col: C.amber, risk: null, bal: '—', pos: [4.5, 0.4, -0.6], bridge: true,
    note: 'Deposit on Ethereum and the matching withdrawal on Arbitrum are linked only with contract evidence on both sides.' },
  { id: 'gap', role: 'Unresolved', addr: '0x2d91…a7f3', chain: 'Ethereum', col: C.amber, risk: null, bal: 'unknown', pos: [3.5, -4, 2.5], gap: true,
    note: 'History beyond this address could not be read from the public source. The gap is listed, not guessed.' },
  { id: 'exchange', role: 'Exchange deposit', addr: '0x3f7a…c055', chain: 'Arbitrum', col: C.cyan, risk: null, bal: '1.80 ETH', pos: [9, -2.2, -1.4], layer: 1,
    note: 'Labelled exchange deposit address; the label shows its source and reliability in the app.' },
];
const EDGES = [
  { from: 'victim', to: 'drainer', amt: 2.5, label: '2.50 ETH', time: '14:02 UTC', t: 0.04 },
  { from: 'drainer', to: 'mixer', amt: 0.1, label: '0.10 ETH', time: '14:06 UTC', t: 0.2 },
  { from: 'drainer', to: 'peel', amt: 2.38, label: '2.38 ETH', time: '14:09 UTC', t: 0.33 },
  { from: 'peel', to: 'bridge', amt: 1.81, label: '1.81 ETH', time: '14:31 UTC', t: 0.5 },
  { from: 'peel', to: 'gap', amt: 0.56, label: '0.56 ETH', time: '14:33 UTC', t: 0.62, gap: true },
  { from: 'bridge', to: 'exchange', amt: 1.8, label: '1.80 ETH', time: '15:10 UTC', t: 0.78, cross: true },
];

export function mount(root) {
  const canvasHost = root.querySelector('.ff-stage');
  const labelHost = root.querySelector('.ff-labels');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const small = Math.min(screen.width, innerWidth) < 760;

  let renderer;
  try {
    renderer = new WebGLRenderer({ antialias: !small, alpha: true, powerPreference: 'high-performance' });
  } catch (e) { root.classList.add('ff-nogl'); return null; }
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, small ? 1.5 : 2));
  canvasHost.appendChild(renderer.domElement);

  const scene = new Scene();
  const camera = new PerspectiveCamera(45, 1, 0.1, 200);
  camera.position.set(0, 7, 21);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.07;
  controls.minDistance = 8; controls.maxDistance = 70; controls.enablePan = !small;
  controls.autoRotate = !reduced; controls.autoRotateSpeed = 0.35;
  controls.target.set(0, 0, 0);

  scene.add(new AmbientLight(0x8fb5ff, 0.6));
  const key = new PointLight(0x7fe9ff, 60, 60); key.position.set(0, 10, 10); scene.add(key);

  // chain layers (Ethereum / Arbitrum)
  const layers = new Group(); scene.add(layers);
  const grid = new GridHelper(30, 30, 0x1b3a5c, 0x0f1f35); grid.position.y = -5.2; grid.material.transparent = true; grid.material.opacity = 0.5; layers.add(grid);
  const arbPlane = new Mesh(new PlaneGeometry(8, 7), new MeshBasicMaterial({ color: C.amber, transparent: true, opacity: 0.035, side: DoubleSide }));
  arbPlane.rotation.x = -Math.PI / 2; arbPlane.position.set(9, -3.6, -1.4); layers.add(arbPlane);

  // glow texture
  const glowTex = (() => {
    const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
    const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.25, 'rgba(255,255,255,.45)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64); return new CanvasTexture(c);
  })();

  // nodes
  const byId = {}; const pickables = [];
  NODES.forEach(n => {
    const grp = new Group(); grp.position.set(...n.pos);
    const geo = n.bridge ? new TorusGeometry(0.75, 0.12, 16, 64) : n.gap ? new IcosahedronGeometry(0.55, 0) : new IcosahedronGeometry(n.id === 'drainer' ? 0.75 : 0.6, 1);
    const mat = new MeshStandardMaterial({ color: n.col, emissive: n.col, emissiveIntensity: 0.55, metalness: 0.3, roughness: 0.25, flatShading: true, transparent: true, opacity: n.gap ? 0.55 : 1, wireframe: !!n.gap });
    const core = new Mesh(geo, mat); core.userData.node = n; grp.add(core); pickables.push(core);
    if (n.bridge) { // dual-ring wormhole
      const ring2 = new Mesh(new TorusGeometry(1.05, 0.05, 12, 64), new MeshBasicMaterial({ color: C.amber, transparent: true, opacity: 0.6 }));
      ring2.rotation.y = Math.PI / 2; grp.add(ring2); grp.userData.ring2 = ring2;
      const disc = new Mesh(new RingGeometry(0.1, 0.7, 48), new MeshBasicMaterial({ color: C.amber, transparent: true, opacity: 0.18, side: DoubleSide, blending: AdditiveBlending }));
      grp.add(disc); grp.userData.disc = disc;
    }
    if (n.risk) { // risk halo
      const halo = new Mesh(new RingGeometry(1.0, 1.08, 64), new MeshBasicMaterial({ color: C.red, transparent: true, opacity: 0.7, side: DoubleSide }));
      grp.add(halo); grp.userData.halo = halo;
    }
    const glow = new Sprite(new SpriteMaterial({ map: glowTex, color: n.col, transparent: true, opacity: 0.55, blending: AdditiveBlending, depthWrite: false }));
    glow.scale.setScalar(n.bridge ? 4 : 3); grp.add(glow);
    scene.add(grp);
    const lbl = document.createElement('button');
    lbl.type = 'button'; lbl.className = 'ff-node' + (n.risk ? ' risk' : '');
    lbl.style.setProperty('--c', HEX(n.col));
    lbl.innerHTML = `<b>${n.role}</b><span class="mono">${n.addr}</span>` +
      (n.risk ? `<em class="rk">${n.risk.level} ${n.risk.score}</em>` : n.attribution ? `<em class="vi">MIXER</em>` : n.gap ? `<em class="am">GAP</em>` : n.bridge ? `<em class="am">BRIDGE</em>` : '') +
      `<small>${n.chain} · ${n.bal}</small>`;
    lbl.addEventListener('click', () => openNode(n));
    labelHost.appendChild(lbl);
    byId[n.id] = { n, grp, core, lbl, home: new Vector3(...n.pos) };
  });

  // edges: tube + particles + pill label
  const edges = EDGES.map((e, i) => {
    const a = byId[e.from].grp.position, b = byId[e.to].grp.position;
    const mid = a.clone().add(b).multiplyScalar(0.5); mid.y += 1.4 + e.amt * 0.25;
    const curve = new QuadraticBezierCurve3(a.clone(), mid, b.clone());
    const col = e.gap ? C.amber : e.cross ? C.amber : byId[e.to].n.col === C.violet ? C.violet : byId[e.from].n.col === C.red ? C.red : C.cyan;
    let obj;
    if (e.gap) {
      const g = new BufferGeometry().setFromPoints(curve.getPoints(64));
      obj = new Line(g, new LineDashedMaterial({ color: col, dashSize: 0.3, gapSize: 0.22, transparent: true, opacity: 0.9 }));
      obj.computeLineDistances();
    } else {
      const g = new TubeGeometry(curve, 80, 0.025 + e.amt * 0.018, 8, false);
      obj = new Mesh(g, new MeshBasicMaterial({ color: col, transparent: true, opacity: 0.55, blending: AdditiveBlending, depthWrite: false }));
    }
    scene.add(obj);
    const count = small ? Math.max(3, Math.round(e.amt * 3)) : Math.max(4, Math.round(e.amt * 6));
    const pg = new BufferGeometry(); pg.setAttribute('position', new BufferAttribute(new Float32Array(count * 3), 3));
    const pts = new Points(pg, new PointsMaterial({ color: col, size: 0.22 + e.amt * 0.05, map: glowTex, transparent: true, depthWrite: false, blending: AdditiveBlending }));
    scene.add(pts);
    const pill = document.createElement('button');
    pill.type = 'button'; pill.className = 'ff-pill'; pill.style.setProperty('--c', HEX(col));
    pill.textContent = `#${i + 1} · ${e.label} · ${e.time}`;
    pill.addEventListener('click', () => openEdge(e, i));
    labelHost.appendChild(pill);
    return { e, curve, obj, pts, count, pill, col, phase: i * 0.13 };
  });

  // ------------------------------------------------------------------ 4D timeline
  const tl = root.querySelector('.ff-timeline');
  const playBtn = tl.querySelector('[data-act="play"]'), scrub = tl.querySelector('input[type=range]');
  const hops = tl.querySelector('.ff-hops');
  hops.innerHTML = EDGES.map((e, i) => `<button type="button" data-hop="${i}">Hop ${i + 1}</button>`).join('');
  tl.querySelector('.ff-hist').innerHTML = EDGES.map(e => `<i style="left:${e.t * 100}%;height:${30 + e.amt * 26}%"></i>`).join('');
  let T = reduced ? 1 : 0, playing = !reduced, speed = 1;
  const setPlay = p => { playing = p; playBtn.textContent = p ? '❚❚' : '▶'; playBtn.setAttribute('aria-label', p ? 'Pause replay' : 'Play replay'); };
  setPlay(playing);
  playBtn.addEventListener('click', () => { if (!playing && T >= 1) T = 0; setPlay(!playing); });
  tl.querySelectorAll('[data-speed]').forEach(b => b.addEventListener('click', () => {
    speed = Number(b.dataset.speed); tl.querySelectorAll('[data-speed]').forEach(x => x.classList.toggle('on', x === b));
  }));
  scrub.addEventListener('input', () => { T = Number(scrub.value) / 1000; setPlay(false); });
  hops.addEventListener('click', ev => {
    const b = ev.target.closest('[data-hop]'); if (!b) return;
    const i = Number(b.dataset.hop); T = Math.min(1, EDGES[i].t + 0.1); setPlay(false); openEdge(EDGES[i], i);
  });

  // ------------------------------------------------------------------ toolbar: view & layout
  let view = '3d';
  const camGoal = { pos: null, target: new Vector3() };
  root.querySelectorAll('[data-view]').forEach(b => b.addEventListener('click', () => {
    view = b.dataset.view; root.querySelectorAll('[data-view]').forEach(x => x.classList.toggle('on', x === b));
    if (view === '2d') { camGoal.pos = new Vector3(0, homeDist * 1.25, 0.01); controls.enableRotate = false; controls.autoRotate = false; }
    else { camGoal.pos = new Vector3(0, 7 * homeDist / 21, homeDist); controls.enableRotate = true; controls.autoRotate = !reduced && view === '3d'; }
    if (view === '4d') { T = 0; setPlay(true); }
  }));
  let layout = 'flow';
  root.querySelectorAll('[data-layout]').forEach(b => b.addEventListener('click', () => {
    layout = b.dataset.layout; root.querySelectorAll('[data-layout]').forEach(x => x.classList.toggle('on', x === b));
    NODES.forEach((n, i) => {
      const o = byId[n.id];
      if (layout === 'flow') o.goal = o.home.clone();
      else { const a = (i / NODES.length) * Math.PI * 2; o.goal = new Vector3(Math.cos(a) * 7, Math.sin(i * 1.7) * 2.5, Math.sin(a) * 7); }
    });
  }));

  // ------------------------------------------------------------------ inspector drawer
  const drawer = root.querySelector('.ff-drawer'), dBody = drawer.querySelector('.ff-dbody');
  drawer.querySelector('.ff-close').addEventListener('click', () => drawer.classList.remove('open'));
  addEventListener('keydown', ev => { if (ev.key === 'Escape') drawer.classList.remove('open'); });
  function gauge(score) {
    const len = 158, off = len - len * score / 100;
    return `<div class="ff-gauge"><svg viewBox="0 0 120 70" aria-hidden="true"><path d="M10 64 A50 50 0 0 1 110 64" class="gt"/><path d="M10 64 A50 50 0 0 1 110 64" class="gv" style="stroke-dashoffset:${off}"/></svg><b>${score}</b><span>${score >= 70 ? 'HIGH' : score >= 40 ? 'MEDIUM' : 'LOW'}</span></div>`;
  }
  function openNode(n) {
    let h = `<span class="ff-kick" style="color:${HEX(n.col)}">${n.role}</span><h3 class="mono">${n.addr}</h3><p class="ff-chain">${n.chain} · balance ${n.bal}</p><p>${n.note}</p>`;
    if (n.risk) h += gauge(n.risk.score) + `<ul class="ff-factors">${n.factors.map(f => `<li><i class="${f[2]}"></i>${f[0]}<em>${f[1]}</em></li>`).join('')}</ul><p class="ff-hint">Every factor shows its evidence in the app. "No match" never means safe.</p>`;
    if (n.evidence) h += `<h4>Evidence</h4><ul class="ff-ev">${n.evidence.map(x => `<li>${x}</li>`).join('')}</ul>`;
    if (n.calls) h += `<h4>Decoded call trace</h4><div class="ff-calls">${n.calls.map(c => `<div><span>${c[0]}</span> <b>${c[1]}</b> <em>${c[2]}</em></div>`).join('')}</div>`;
    if (n.attribution) h += `<p><span class="ff-badge vi">${n.attribution}</span> Signature-only events are never attributed.</p>`;
    h += actions();
    show(h);
  }
  function openEdge(e, i) {
    const f = byId[e.from].n, t = byId[e.to].n;
    let h = `<span class="ff-kick">Hop ${i + 1} · ${e.time}</span><h3>${e.label}</h3><p class="ff-chain mono">${f.addr} → ${t.addr}</p>`;
    h += e.gap ? '<p>The receiving address could not be followed further from the public source. AMLPro lists this gap instead of guessing where the funds went.</p>'
      : e.cross ? '<p>Bridge withdrawal on Arbitrum matched to the Ethereum deposit with contract evidence on both sides.</p>'
      : `<p>Transfer from <b>${f.role}</b> to <b>${t.role}</b>.</p>`;
    h += actions(); show(h);
  }
  function actions() {
    return '<div class="ff-acts"><a class="ff-btn" href="/dashboard/#cases">Open case</a><a class="ff-btn ghost" href="/dashboard/#watchlist">Add to watchlist</a></div><p class="ff-hint">Sign-in required. Demo data: these addresses are illustrative.</p>';
  }
  function show(h) { dBody.innerHTML = h; drawer.classList.add('open'); }

  // ------------------------------------------------------------------ picking
  const ray = new Raycaster(), mouse = new Vector2();
  let downAt = null;
  renderer.domElement.addEventListener('pointerdown', ev => { downAt = [ev.clientX, ev.clientY]; controls.autoRotate = false; });
  renderer.domElement.addEventListener('pointerup', ev => {
    if (!downAt || Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) > 5) return;
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(mouse, camera);
    const hit = ray.intersectObjects(pickables)[0];
    if (hit) openNode(hit.object.userData.node);
  });

  // ------------------------------------------------------------------ resize & loop
  let W = 0, H = 0, homeDist = 21, fitted = false;
  function resize() {
    W = canvasHost.clientWidth; H = canvasHost.clientHeight;
    renderer.setSize(W, H, false); camera.aspect = W / Math.max(H, 1); camera.updateProjectionMatrix();
    // fit the whole trace on narrow screens
    homeDist = 21 * Math.max(1, 1.45 / camera.aspect);
    if (!fitted) { camera.position.set(0, 7 * homeDist / 21, homeDist); fitted = true; }
  }
  new ResizeObserver(resize).observe(canvasHost); resize();

  const tmp = new Vector3();
  function place(el, v, show) {
    tmp.copy(v).project(camera);
    const vis = show && tmp.z < 1 && Math.abs(tmp.x) < 1.15 && Math.abs(tmp.y) < 1.15;
    el.style.opacity = vis ? '' : '0'; el.style.pointerEvents = vis ? '' : 'none';
    if (vis) el.style.transform = `translate(${(tmp.x * 0.5 + 0.5) * W}px,${(-tmp.y * 0.5 + 0.5) * H}px)`;
  }

  let last = performance.now(), raf = 0, visible = true;
  function frame(now) {
    raf = 0;
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    if (playing) { T = Math.min(1, T + dt * 0.08 * speed); if (T >= 1 && view !== '4d') setPlay(false); if (T >= 1 && view === '4d') T = 0; }
    scrub.value = String(Math.round(T * 1000));
    hops.querySelectorAll('button').forEach((b, i) => b.classList.toggle('on', T >= EDGES[i].t));
    // layout transitions
    NODES.forEach(n => { const o = byId[n.id]; if (o.goal) o.grp.position.lerp(o.goal, 0.06); });
    if (camGoal.pos) { camera.position.lerp(camGoal.pos, 0.08); if (camera.position.distanceTo(camGoal.pos) < 0.05) camGoal.pos = null; }
    const time = now / 1000;
    // edges
    edges.forEach(ed => {
      const a = byId[ed.e.from].grp.position, b = byId[ed.e.to].grp.position;
      if (layout !== 'flow' || NODES.some(n => byId[n.id].goal && byId[n.id].grp.position.distanceTo(byId[n.id].goal) > 0.01)) {
        ed.curve.v0.copy(a); ed.curve.v2.copy(b); ed.curve.v1.copy(a).add(b).multiplyScalar(0.5); ed.curve.v1.y += 1.4 + ed.e.amt * 0.25;
        if (ed.e.gap) { ed.obj.geometry.setFromPoints(ed.curve.getPoints(64)); ed.obj.computeLineDistances(); }
        else { ed.obj.geometry.dispose(); ed.obj.geometry = new TubeGeometry(ed.curve, 80, 0.025 + ed.e.amt * 0.018, 8, false); }
      }
      const p = Math.max(0, Math.min(1, (T - ed.e.t) / 0.12)); // reveal progress
      if (ed.e.gap) { ed.obj.material.opacity = 0.9 * p; ed.obj.material.dashOffset = -time * 0.6; }
      else { const idx = ed.obj.geometry.index; ed.obj.geometry.setDrawRange(0, Math.floor((idx ? idx.count : 0) * p)); }
      const arr = ed.pts.geometry.attributes.position.array;
      for (let k = 0; k < ed.count; k++) {
        const u = ((time * (0.12 + ed.e.amt * 0.05) + k / ed.count + ed.phase) % 1) * p;
        ed.curve.getPoint(u, tmp); arr[k * 3] = tmp.x; arr[k * 3 + 1] = tmp.y; arr[k * 3 + 2] = tmp.z;
      }
      ed.pts.geometry.attributes.position.needsUpdate = true; ed.pts.visible = p > 0.02;
      place(ed.pill, ed.curve.getPoint(0.5), p > 0.6);
    });
    NODES.forEach(n => {
      const o = byId[n.id];
      const reached = n.id === 'victim' || EDGES.some(e => e.to === n.id && T >= e.t + 0.08);
      o.grp.scale.lerp(tmp.setScalar(reached ? 1 : 0.35), 0.08);
      o.core.rotation.y += dt * 0.4;
      if (o.grp.userData.ring2) { o.grp.userData.ring2.rotation.x += dt * 1.2; o.grp.userData.disc.rotation.z -= dt * 2; }
      if (o.grp.userData.halo) { const s = 1 + 0.08 * Math.sin(time * 3); o.grp.userData.halo.scale.setScalar(s); o.grp.userData.halo.lookAt(camera.position); }
      place(o.lbl, o.grp.position.clone().add(new Vector3(0, -1.0, 0)), reached || T < 0.02);
    });
    controls.update();
    renderer.render(scene, camera);
    schedule();
  }
  function schedule() { if (!raf && visible && !document.hidden) raf = requestAnimationFrame(frame); }
  new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible) { last = performance.now(); schedule(); } }).observe(root);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { last = performance.now(); schedule(); } });
  renderer.domElement.addEventListener('webglcontextlost', ev => { ev.preventDefault(); root.classList.add('ff-nogl'); });
  root.classList.add('ff-ready');
  schedule();
  return { replay() { T = 0; setPlay(true); } };
}

// ------------------------------------------------------------------ omni-search (format recognition only)
const FORMATS = [
  [/^0x[0-9a-fA-F]{64}$/, ['EVM tx'], 'EVM transaction hash'],
  [/^0x[0-9a-fA-F]{40}$/, ['ETH', 'ARB', 'OP', 'BSC', 'POL', '+ EVM'], 'EVM address: the same format on every EVM chain, so you choose the chain'],
  [/^T[1-9A-HJ-NP-Za-km-z]{33}$/, ['TRON'], 'TRON address'],
  [/^(bc1|[13])[a-zA-HJ-NP-Z0-9]{25,62}$/, ['BTC'], 'Bitcoin address'],
  [/^(ltc1|[LM])[a-zA-HJ-NP-Z0-9]{25,62}$/, ['LTC'], 'Litecoin address'],
  [/^r[1-9A-HJ-NP-Za-km-z]{24,34}$/, ['XRP'], 'XRP Ledger address'],
  [/^[0-9a-fA-F]{64}$/, ['BTC tx', 'TRON tx', '+ more'], 'Transaction hash: several networks use this format'],
  [/^[1-9A-HJ-NP-Za-km-z]{32,44}$/, ['SOL'], 'Solana address'],
];
export function detect(q) {
  for (const [re, pills, note] of FORMATS) if (re.test(q)) return { pills, note };
  return null;
}

function boot() {
  const root = document.getElementById('ff3d');
  if (root) {
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    let api = null;
    const start = () => { if (!api) api = mount(root); };
    if (reduced) root.classList.add('ff-reduced');
    // load lazily when the canvas approaches the viewport
    new IntersectionObserver((es, io) => { if (es[0].isIntersecting) { start(); io.disconnect(); } }, { rootMargin: '200px' }).observe(root);
    document.querySelectorAll('[data-demo-trace]').forEach(b => b.addEventListener('click', () => {
      root.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'center' }); start(); api && api.replay();
    }));
  }
  const q = document.getElementById('q'), pills = document.getElementById('omniPills');
  if (q && pills) {
    q.addEventListener('input', () => {
      const v = q.value.trim(), d = v ? detect(v) : null;
      pills.innerHTML = d ? d.pills.map(p => `<span class="pill">${p}</span>`).join('') + `<small>${d.note}</small>` : (v ? '<small>Format not recognised yet. Check the address.</small>' : '');
    });
  }
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
