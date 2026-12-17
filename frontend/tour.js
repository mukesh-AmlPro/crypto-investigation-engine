// AMLPro home page: auto-playing product tour (illustrative scenes, no live data) and module links.
'use strict';
(function () {
  const root = document.getElementById('tour');
  if (!root) return;
  const tabs = [...root.querySelectorAll('.ttab')], scenes = [...root.querySelectorAll('.scene')];
  const motion = window.matchMedia?.('(prefers-reduced-motion: reduce)');
  const btn = document.getElementById('tourPause');
  if (!btn || !tabs.length || tabs.length !== scenes.length) return;
  const DUR = 7000;
  let idx = 0, timer = null, started = 0, paused = false, visible = false;

  tabs.forEach((tab, i) => {
    tab.id = 'tour-tab-' + i;
    const scene = scenes[i];
    scene.id = 'tour-panel-' + i;
    scene.setAttribute('role', 'tabpanel');
    scene.setAttribute('aria-labelledby', tab.id);
    tab.setAttribute('aria-controls', scene.id);
  });

  function show(i) {
    idx = (i + scenes.length) % scenes.length;
    tabs.forEach((t, k) => { t.tabIndex = k === idx ? 0 : -1; t.classList.toggle('on', k === idx); t.setAttribute('aria-selected', String(k === idx)); t.style.setProperty('--p', '0'); });
    scenes.forEach((s, k) => {
      s.classList.remove('play');
      s.hidden = k !== idx;
    });
    // restart the scene's CSS animations
    void scenes[idx].offsetWidth;
    scenes[idx].classList.add('play');
    started = performance.now();
  }
  let focused = false;
  function tick(now) {
    const progress = Math.min(1, Math.max(0, (now - started) / DUR));
    tabs[idx].style.setProperty('--p', String(progress));
    if (progress >= 1) show(idx + 1);
    timer = requestAnimationFrame(tick);
  }

  function syncPlayback() {
    btn.hidden = !!motion?.matches;
    const running = visible && !document.hidden && !paused && !focused && !btn.hidden;
    // A keyboard-selected scene must still be able to reveal its content.
    root.classList.toggle('paused', paused || !visible || document.hidden);
    if (running && timer === null) {
      started = performance.now() - (parseFloat(tabs[idx].style.getPropertyValue('--p')) || 0) * DUR;
      timer = requestAnimationFrame(tick);
    } else if (!running && timer !== null) {
      cancelAnimationFrame(timer);
      timer = null;
    }
  }

  tabs.forEach((tab, k) => tab.addEventListener('click', () => show(k)));
  root.addEventListener('focusin', event => {
    focused = tabs.includes(event.target);
    syncPlayback();
  });
  root.addEventListener('focusout', event => {
    focused = tabs.includes(event.relatedTarget);
    syncPlayback();
  });
  root.addEventListener('keydown', event => {
    const index = tabs.indexOf(event.target);
    if (index < 0) return;
    let next;
    switch (event.key) {
      case 'Home': next = 0; break;
      case 'End': next = tabs.length - 1; break;
      case 'ArrowRight': case 'ArrowDown': next = index + 1; break;
      case 'ArrowLeft': case 'ArrowUp': next = index - 1; break;
      default: return;
    }
    event.preventDefault();
    show(next);
    tabs[idx].focus();
    tabs[idx].scrollIntoView?.({block:'nearest', inline:'nearest', behavior:'instant'});
  });
  btn.addEventListener('click', () => {
    paused = !paused;
    btn.textContent = paused ? '▶ Play' : '❚❚ Pause';
    btn.setAttribute('aria-pressed', String(paused));
    syncPlayback();
  });
  show(0);
  motion?.addEventListener?.('change', syncPlayback);
  document.addEventListener('visibilitychange', syncPlayback);
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(entries => {
      visible = entries[entries.length - 1].isIntersecting;
      syncPlayback();
    }).observe(root);
  } else visible = true;
  syncPlayback();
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
