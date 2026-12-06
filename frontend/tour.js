// AMLPro home page: auto-playing product tour (illustrative scenes, no live data) and module links.
'use strict';
(function () {
  const root = document.getElementById('tour');
  if (!root) return;
  const tabs = [...root.querySelectorAll('.ttab')], scenes = [...root.querySelectorAll('.scene')];
  const reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const DUR = 7000;
  let idx = 0, timer = null, started = 0, paused = false, visible = false;

  function show(i) {
    idx = (i + scenes.length) % scenes.length;
    tabs.forEach((t, k) => { t.classList.toggle('on', k === idx); t.setAttribute('aria-selected', String(k === idx)); t.style.setProperty('--p', '0'); });
    scenes.forEach((s, k) => {
      s.classList.remove('play');
      s.hidden = k !== idx;
    });
    // restart the scene's CSS animations
    void scenes[idx].offsetWidth;
    scenes[idx].classList.add('play');
    started = performance.now();
  }
  function tick(now) {
    if (!paused && visible && !reduced) {
      const p = Math.min(1, (now - started) / DUR);
      tabs[idx].style.setProperty('--p', String(p));
      if (p >= 1) show(idx + 1);
    } else {
      started = now - (parseFloat(tabs[idx].style.getPropertyValue('--p')) || 0) * DUR;
    }
    timer = requestAnimationFrame(tick);
  }
  tabs.forEach((t, k) => t.addEventListener('click', () => show(k)));
  root.addEventListener('keydown', e => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); show(idx + 1); tabs[idx].focus(); }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); show(idx - 1); tabs[idx].focus(); }
  });
  const btn = document.getElementById('tourPause');
  btn.addEventListener('click', () => {
    paused = !paused;
    btn.textContent = paused ? '▶ Play' : '❚❚ Pause';
    btn.setAttribute('aria-pressed', String(paused));
    root.classList.toggle('paused', paused);
  });
  if (reduced) { btn.hidden = true; }
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(es => es.forEach(e => { visible = e.isIntersecting; })).observe(root);
  } else visible = true;
  show(0);
  timer = requestAnimationFrame(tick);
})();

// 3D tilt + spotlight border on module and solution cards (pointer devices only; respects reduced motion).
(function () {
  const reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const fine = window.matchMedia && matchMedia('(hover: hover) and (pointer: fine)').matches;
  if (reduced || !fine) return;
  document.querySelectorAll('.mod, .tilt').forEach(card => {
    card.addEventListener('pointermove', e => {
      const r = card.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
      card.style.setProperty('--rx', ((0.5 - y) * 10).toFixed(2) + 'deg');
      card.style.setProperty('--ry', ((x - 0.5) * 12).toFixed(2) + 'deg');
      card.style.setProperty('--mx', (x * 100).toFixed(1) + '%');
      card.style.setProperty('--my', (y * 100).toFixed(1) + '%');
    });
    card.addEventListener('pointerleave', () => { card.style.setProperty('--rx', '0deg'); card.style.setProperty('--ry', '0deg'); });
  });
})();
