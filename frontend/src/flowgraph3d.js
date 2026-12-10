// AMLPro investigation canvas in 3D (Phase B A13).
// Draws exactly the model the 2D canvas is showing (same filters, same addresses, same transfer groups).
// Selecting a node or an edge calls back into the 2D canvas, so the evidence panel is the same in both views.
// Source file; the served bundle is frontend/flowgraph3d.bundle.js (build: scripts/build_frontend.sh).
import {
  BufferGeometry, Color, ConeGeometry, Float32BufferAttribute, Group, Line, LineBasicMaterial, Mesh, MeshBasicMaterial,
  PerspectiveCamera, Quaternion, Raycaster, Scene, SphereGeometry, Sprite, SpriteMaterial, CanvasTexture, Vector2, Vector3,
  WebGLRenderer,
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

const COLOURS = { seed: 0x4fe0b3, bad: 0xff3b5c, risk: 0xf59e0b, bridge: 0xc79bff, '': 0x9fb3c8 };
const SCALE = 1 / 60;
const PLANE_GAP = 6;

export function webglAvailable() {
  try {
    const c = document.createElement('canvas');
    return !!(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl')));
  } catch (e) { return false; }
}

function labelSprite(text, colour) {
  const c = document.createElement('canvas'), ctx = c.getContext('2d');
  c.width = 512; c.height = 96;
  ctx.font = '600 34px system-ui, sans-serif';
  ctx.fillStyle = 'rgba(20,12,6,0.78)';
  const w = Math.min(500, ctx.measureText(text).width + 28);
  ctx.fillRect((512 - w) / 2, 18, w, 58);
  ctx.fillStyle = colour; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(text, 256, 48, 480);
  const sprite = new Sprite(new SpriteMaterial({ map: new CanvasTexture(c), depthWrite: false, transparent: true }));
  sprite.scale.set(4.4, 0.83, 1);
  return sprite;
}

/**
 * model = {nodes: [{id, title, cls, x, y, net, seed}], edges: [{key, from, to, label, hot, link}], networks: [net]}
 * opts = {onSelectNode(id), onSelectEdge(key), reduced: bool}
 */
export function mount(container, model, opts = {}) {
  if (!webglAvailable()) throw new Error('WebGL is not available in this browser');
  const width = () => Math.max(320, container.clientWidth), height = () => Math.max(320, container.clientHeight);
  const renderer = new WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.setSize(width(), height());
  renderer.domElement.tabIndex = 0;
  renderer.domElement.setAttribute('role', 'img');
  renderer.domElement.setAttribute('aria-label', `3D fund-flow view: ${model.nodes.length} addresses and ${model.edges.length} connections. ` +
    'Use the address list or the table for keyboard access. Arrow keys rotate, plus and minus zoom.');
  container.appendChild(renderer.domElement);

  const scene = new Scene();
  const camera = new PerspectiveCamera(32, width() / height(), 0.1, 4000);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = !opts.reduced;
  controls.autoRotate = false;

  const planes = new Map((model.networks || []).map((n, i) => [n, i]));
  const pos = new Map();
  let cx = 0, cy = 0;
  model.nodes.forEach(n => { cx += n.x; cy += n.y; });
  cx /= Math.max(1, model.nodes.length); cy /= Math.max(1, model.nodes.length);
  const graph = new Group(); scene.add(graph);
  const pickable = [];
  const nodeGeo = new SphereGeometry(0.42, 24, 16);
  for (const n of model.nodes) {
    const p = new Vector3((n.x - cx) * SCALE, -(n.y - cy) * SCALE, -(planes.get(n.net) || 0) * PLANE_GAP);
    pos.set(n.id, p);
    const colour = COLOURS[n.seed ? 'seed' : n.cls] ?? COLOURS[''];
    const mesh = new Mesh(nodeGeo, new MeshBasicMaterial({ color: colour }));
    mesh.position.copy(p); mesh.userData = { kind: 'node', id: n.id };
    graph.add(mesh); pickable.push(mesh);
    const label = labelSprite(n.title, '#' + new Color(colour).getHexString());
    label.position.set(p.x, p.y + 0.85, p.z); graph.add(label);
  }
  const up = new Vector3(0, 1, 0);
  for (const e of model.edges) {
    const a = pos.get(e.from), b = pos.get(e.to);
    if (!a || !b) continue;
    const colour = e.link ? COLOURS.bridge : e.hot ? COLOURS.risk : 0x6f8299;
    const geo = new BufferGeometry().setAttribute('position', new Float32BufferAttribute([a.x, a.y, a.z, b.x, b.y, b.z], 3));
    graph.add(new Line(geo, new LineBasicMaterial({ color: colour })));
    const dir = new Vector3().subVectors(b, a), len = dir.length();
    if (len < 0.01) continue;
    dir.normalize();
    const cone = new Mesh(new ConeGeometry(0.16, 0.5, 12), new MeshBasicMaterial({ color: colour }));
    cone.position.copy(a).addScaledVector(dir, len - 0.6);
    cone.quaternion.copy(new Quaternion().setFromUnitVectors(up, dir));
    cone.userData = { kind: 'edge', id: e.key };
    graph.add(cone); pickable.push(cone);
  }

  const depth = PLANE_GAP * Math.max(0, planes.size - 1);
  const radius = Math.max(4, ...[...pos.values()].map(p => Math.hypot(p.x, p.y)));
  const centre = new Vector3();
  pos.forEach(p => centre.add(p));
  centre.divideScalar(Math.max(1, pos.size));
  const home = () => {
    controls.target.copy(centre);
    // Narrow field of view keeps spheres round near the edges; distance compensates.
    camera.position.set(centre.x + radius * 0.3, centre.y + radius * 0.45, centre.z + radius * 2.1 + 5 + depth * 0.8);
    controls.update();
  };
  home();

  let frame = 0, alive = true;
  const draw = () => { renderer.render(scene, camera); };
  const loop = () => { if (!alive) return; controls.update(); draw(); frame = requestAnimationFrame(loop); };
  if (opts.reduced) { controls.addEventListener('change', draw); draw(); } else loop();

  const ray = new Raycaster(), ptr = new Vector2();
  let down = null;
  const onDown = ev => { down = [ev.clientX, ev.clientY]; };
  const onUp = ev => {
    if (!down || Math.hypot(ev.clientX - down[0], ev.clientY - down[1]) > 5) return;
    const r = renderer.domElement.getBoundingClientRect();
    ptr.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, camera);
    const hit = ray.intersectObjects(pickable, false)[0];
    if (!hit) return;
    const d = hit.object.userData;
    if (d.kind === 'node' && opts.onSelectNode) opts.onSelectNode(d.id);
    if (d.kind === 'edge' && opts.onSelectEdge) opts.onSelectEdge(d.id);
  };
  const onKey = ev => {
    const step = 0.12, keys = { ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] };
    if (keys[ev.key]) {
      const off = camera.position.clone().sub(controls.target);
      off.applyAxisAngle(new Vector3(0, 1, 0), keys[ev.key][0]);
      const right = new Vector3().crossVectors(off, camera.up).normalize();
      off.applyAxisAngle(right, keys[ev.key][1]);
      camera.position.copy(controls.target).add(off);
    } else if (ev.key === '+' || ev.key === '=') camera.position.lerp(controls.target, 0.15);
    else if (ev.key === '-' || ev.key === '_') camera.position.sub(controls.target).multiplyScalar(1.15).add(controls.target);
    else if (ev.key === 'Home') home();
    else return;
    ev.preventDefault(); controls.update(); draw();
  };
  const onResize = () => { camera.aspect = width() / height(); camera.updateProjectionMatrix(); renderer.setSize(width(), height()); draw(); };
  renderer.domElement.addEventListener('pointerdown', onDown);
  renderer.domElement.addEventListener('pointerup', onUp);
  renderer.domElement.addEventListener('keydown', onKey);
  window.addEventListener('resize', onResize);
  // The view is often mounted while its panel is still being laid out; follow the container's real size.
  const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(onResize) : null;
  if (observer) observer.observe(container);

  return {
    focus(id) {
      const p = pos.get(id); if (!p) return;
      const off = camera.position.clone().sub(controls.target);
      controls.target.copy(p); camera.position.copy(p).add(off.setLength(Math.min(off.length(), 14)));
      controls.update(); draw();
    },
    destroy() {
      alive = false; cancelAnimationFrame(frame);
      window.removeEventListener('resize', onResize);
      if (observer) observer.disconnect();
      controls.dispose();
      scene.traverse(o => { o.geometry && o.geometry.dispose(); if (o.material) { o.material.map && o.material.map.dispose(); o.material.dispose(); } });
      renderer.dispose(); renderer.domElement.remove();
    },
  };
}
