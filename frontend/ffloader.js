// Loads the interactive 3D investigation demo (about 600 KB) only when it is needed: when the demo nears the
// viewport, when the visitor focuses the search box (network detection lives in the same bundle), or when they
// press "Try demo trace". This keeps the first page load light; the hero globe loads separately.
const SRC = '/dashboard/fundflow3d.bundle.js';
let loading = null;
const load = () => loading || (loading = import(SRC));

const demo = document.getElementById('ff3d');
if (demo && 'IntersectionObserver' in window) {
  new IntersectionObserver((es, io) => { if (es[0].isIntersecting) { load(); io.disconnect(); } }, { rootMargin: '900px' }).observe(demo);
} else {
  load();
}

const q = document.getElementById('q');
if (q) {
  const wake = () => load().then(() => q.dispatchEvent(new Event('input')));
  q.addEventListener('focus', wake, { once: true });
  q.addEventListener('input', wake, { once: true });
}

document.querySelectorAll('[data-demo-trace]').forEach(btn => btn.addEventListener('click', function first(e) {
  if (btn.dataset.ffReady) return;
  e.preventDefault(); e.stopImmediatePropagation();
  load().then(() => { btn.dataset.ffReady = '1'; btn.removeEventListener('click', first, true); btn.click(); });
}, true));
