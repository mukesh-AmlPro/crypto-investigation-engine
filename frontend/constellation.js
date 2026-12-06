// AMLPro hero: an original WebGL "investigation constellation". Wallet clusters float in 3D space,
// fund flows travel between them as light pulses, and the camera responds to time, pointer and scroll.
// Decorative and illustrative only (not live data). Raw WebGL, no library, CSP-friendly.
// Performance: DPR capped, fewer points on small screens, paused off-screen or in a hidden tab,
// static fallback for prefers-reduced-motion or missing WebGL.
'use strict';
(function () {
  const canvas = document.getElementById('constellation');
  if (!canvas) return;
  const reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const gl = canvas.getContext('webgl', {antialias: true, alpha: true, premultipliedAlpha: false});
  if (!gl || reduced) { canvas.classList.add('fallback'); return; }
  const small = Math.min(screen.width, innerWidth) < 760;

  // ------------------------------------------------------------ deterministic random (same scene each visit)
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
  const gauss = () => { let u = 0, v = 0; while (!u) u = rnd(); while (!v) v = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); };

  // ------------------------------------------------------------ scene
  const PALETTE = [[0.22, 0.78, 0.85], [0.31, 0.55, 1.0], [0.61, 0.48, 1.0], [0.24, 0.84, 0.6], [0.98, 0.44, 0.52], [0.96, 0.73, 0.26]];
  const CLUSTERS = small ? 7 : 11, PER = small ? 34 : 60;
  const centers = [];
  for (let c = 0; c < CLUSTERS; c++) {
    const a = (c / CLUSTERS) * Math.PI * 2 + rnd() * 0.4, r = 2.2 + rnd() * 1.6;
    centers.push({p: [Math.cos(a) * r, (rnd() - 0.5) * 2.2, Math.sin(a) * r], col: PALETTE[c % PALETTE.length], risky: c === 3});
  }
  const pts = [], cols = [], sizes = [];
  const nodesBy = centers.map(() => []);
  centers.forEach((ce, ci) => {
    for (let k = 0; k < PER; k++) {
      const s = k === 0 ? 0 : 0.42;
      const p = [ce.p[0] + gauss() * s, ce.p[1] + gauss() * s, ce.p[2] + gauss() * s];
      nodesBy[ci].push(pts.length / 3);
      pts.push(...p); cols.push(...ce.col); sizes.push(k === 0 ? 14 : 2.4 + rnd() * 3.6);
    }
  });
  // background dust
  const DUST = small ? 220 : 520;
  for (let i = 0; i < DUST; i++) { pts.push((rnd() - 0.5) * 22, (rnd() - 0.5) * 12, (rnd() - 0.5) * 22); cols.push(0.55, 0.65, 0.85); sizes.push(0.8 + rnd()); }
  const node = i => [pts[i * 3], pts[i * 3 + 1], pts[i * 3 + 2]];

  // edges: hub-to-member inside clusters, plus flow paths between clusters
  const lines = [], lcols = [];
  const edge = (a, b, col, alpha) => { lines.push(...node(a), ...node(b)); lcols.push(...col, alpha, ...col, alpha); };
  nodesBy.forEach((ids, ci) => { for (let k = 1; k < ids.length; k += 2) edge(ids[0], ids[k], centers[ci].col, 0.16); });
  const flows = [];
  for (let c = 0; c < CLUSTERS; c++) {
    for (const d of [1, 3]) {
      const t = (c + d) % CLUSTERS;
      const a = nodesBy[c][1 + Math.floor(rnd() * (PER - 1))], b = nodesBy[t][1 + Math.floor(rnd() * (PER - 1))];
      flows.push({a: node(a), b: node(b), lift: 0.8 + rnd() * 1.4, col: d === 3 ? [0.61, 0.48, 1.0] : centers[c].col, speed: 0.08 + rnd() * 0.1, off: rnd()});
    }
  }
  const SEG = 24;
  const curve = (f, t) => { const m = [(f.a[0] + f.b[0]) / 2, (f.a[1] + f.b[1]) / 2 + f.lift, (f.a[2] + f.b[2]) / 2], u = 1 - t;
    return [0, 1, 2].map(i => u * u * f.a[i] + 2 * u * t * m[i] + t * t * f.b[i]); };
  flows.forEach(f => { for (let s = 0; s < SEG; s++) { lines.push(...curve(f, s / SEG), ...curve(f, (s + 1) / SEG)); lcols.push(...f.col, 0.34, ...f.col, 0.34); } });

  // ------------------------------------------------------------ GL programs
  const VS = `attribute vec3 p;attribute vec4 c;attribute float s;uniform mat4 m;uniform float dpr;varying vec4 vc;
    void main(){vec4 q=m*vec4(p,1.0);gl_Position=q;float depth=clamp(1.0-q.z/30.0,0.25,1.0);vc=vec4(c.rgb,c.a*depth);
    gl_PointSize=s*dpr*(14.0/max(q.w,1.0));}`;
  const FS_PT = `precision mediump float;varying vec4 vc;void main(){vec2 d=gl_PointCoord-0.5;float r=length(d);
    float a=smoothstep(0.5,0.0,r);a=a*a;gl_FragColor=vec4(vc.rgb+a*0.25,vc.a*a);}`;
  const FS_LN = `precision mediump float;varying vec4 vc;void main(){gl_FragColor=vc;}`;
  function prog(vs, fs) {
    const mk = (t, src) => { const sh = gl.createShader(t); gl.shaderSource(sh, src); gl.compileShader(sh); return sh; };
    const pr = gl.createProgram(); gl.attachShader(pr, mk(gl.VERTEX_SHADER, vs)); gl.attachShader(pr, mk(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(pr);
    if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error('shader');
    return pr;
  }
  let P, L;
  try { P = prog(VS, FS_PT); L = prog(VS, FS_LN); } catch (e) { canvas.classList.add('fallback'); return; }
  const buf = (data, dyn) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, dyn ? gl.DYNAMIC_DRAW : gl.STATIC_DRAW); return b; };
  const ptCol = []; for (let i = 0; i < sizes.length; i++) ptCol.push(cols[i * 3], cols[i * 3 + 1], cols[i * 3 + 2], i < CLUSTERS * PER ? 0.9 : 0.35);
  const B = {pp: buf(new Float32Array(pts)), pc: buf(new Float32Array(ptCol)), ps: buf(new Float32Array(sizes)),
    lp: buf(new Float32Array(lines)), lc: buf(new Float32Array(lcols)), ls: buf(new Float32Array(lines.length / 3).fill(1))};
  const PULSES = flows.length * 2;
  const pulseP = new Float32Array(PULSES * 3), pulseC = new Float32Array(PULSES * 4), pulseS = new Float32Array(PULSES);
  B.qp = buf(pulseP, true); B.qc = buf(pulseC, true); B.qs = buf(pulseS, true);
  function bind(pr, p, c, s) {
    for (const [name, b, n] of [['p', p, 3], ['c', c, 4], ['s', s, 1]]) {
      const loc = gl.getAttribLocation(pr, name); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, n, gl.FLOAT, false, 0, 0);
    }
  }

  // ------------------------------------------------------------ camera
  function matrix(t, w, h) {
    const yaw = t * 0.05 + pointer.x * 0.35, pitch = 0.28 + pointer.y * 0.18;
    const dist = 9.5 - scrollK * 3.5;
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    // view = translate(0,0,-dist) * rotX(pitch) * rotY(yaw); proj = perspective
    const f = 1 / Math.tan(0.5 * 0.9), asp = w / h, n = 0.1, fa = 60;
    const v = [cy, sy * sp, -sy * cp, 0, 0, cp, sp, 0, sy, -cy * sp, cy * cp, 0, 0, 0, -dist, 1];
    const pr = [f / asp, 0, 0, 0, 0, f, 0, 0, 0, 0, (fa + n) / (n - fa), -1, 0, 0, (2 * fa * n) / (n - fa), 0];
    const out = new Float32Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) { let s = 0; for (let k = 0; k < 4; k++) s += pr[k * 4 + r] * v[c * 4 + k]; out[c * 4 + r] = s; }
    return out;
  }
  const pointer = {x: 0, y: 0, tx: 0, ty: 0};
  let scrollK = 0;
  addEventListener('pointermove', e => { pointer.tx = e.clientX / innerWidth - 0.5; pointer.ty = e.clientY / innerHeight - 0.5; }, {passive: true});
  addEventListener('scroll', () => { scrollK = Math.min(1, scrollY / innerHeight); }, {passive: true});

  let dpr = 1, W = 0, H = 0;
  function resize() {
    dpr = Math.min(devicePixelRatio || 1, small ? 1.5 : 2);
    W = canvas.clientWidth; H = canvas.clientHeight;
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    gl.viewport(0, 0, canvas.width, canvas.height);
  }
  addEventListener('resize', resize); resize();
  gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
  gl.clearColor(0, 0, 0, 0);

  let raf = 0, visible = true;
  const t0 = performance.now();
  function frame(now) {
    raf = 0;
    const t = (now - t0) / 1000;
    pointer.x += (pointer.tx - pointer.x) * 0.04; pointer.y += (pointer.ty - pointer.y) * 0.04;
    flows.forEach((f, i) => {
      for (let j = 0; j < 2; j++) {
        const k = i * 2 + j, u = (t * f.speed + f.off + j * 0.5) % 1, q = curve(f, u);
        pulseP.set(q, k * 3); pulseC.set([f.col[0], f.col[1], f.col[2], Math.sin(u * Math.PI)], k * 4); pulseS[k] = 9;
      }
    });
    const m = matrix(t, W, H);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(L); gl.uniformMatrix4fv(gl.getUniformLocation(L, 'm'), false, m); gl.uniform1f(gl.getUniformLocation(L, 'dpr'), dpr);
    bind(L, B.lp, B.lc, B.ls); gl.drawArrays(gl.LINES, 0, lines.length / 3);
    gl.useProgram(P); gl.uniformMatrix4fv(gl.getUniformLocation(P, 'm'), false, m); gl.uniform1f(gl.getUniformLocation(P, 'dpr'), dpr);
    bind(P, B.pp, B.pc, B.ps); gl.drawArrays(gl.POINTS, 0, sizes.length);
    gl.bindBuffer(gl.ARRAY_BUFFER, B.qp); gl.bufferSubData(gl.ARRAY_BUFFER, 0, pulseP);
    gl.bindBuffer(gl.ARRAY_BUFFER, B.qc); gl.bufferSubData(gl.ARRAY_BUFFER, 0, pulseC);
    gl.bindBuffer(gl.ARRAY_BUFFER, B.qs); gl.bufferSubData(gl.ARRAY_BUFFER, 0, pulseS);
    bind(P, B.qp, B.qc, B.qs); gl.drawArrays(gl.POINTS, 0, PULSES);
    canvas.classList.add('ready');
    schedule();
  }
  function schedule() { if (!raf && visible && !document.hidden) raf = requestAnimationFrame(frame); }
  function stop() { if (raf) cancelAnimationFrame(raf); raf = 0; }
  new IntersectionObserver(es => { visible = es[0].isIntersecting; visible ? schedule() : stop(); }).observe(canvas);
  document.addEventListener('visibilitychange', () => document.hidden ? stop() : schedule());
  canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); stop(); canvas.classList.add('fallback'); });
  schedule();
})();
