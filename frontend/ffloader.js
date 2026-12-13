// Loads the interactive 3D investigation demo (about 600 KB) only when it is needed: when the demo nears the
// viewport, when the visitor focuses the search box (network detection lives in the same bundle), or when they
// press "Try demo trace". This keeps the first page load light; the hero globe loads separately.
const SRC = '/dashboard/fundflow3d.bundle.js';
let loading = null;
const load = () => loading || (loading = import(SRC).then(() => true, () => {
  demo?.classList.add('ff-nogl');
  const fallback = demo?.querySelector('.ff-fallback');
  if (fallback) fallback.setAttribute('role', 'status');
  return false;
}));

const demo = document.getElementById('ff3d');
if (demo) {
  let defaultViewApplied = false;
  const syncViewPressed = () => {
    demo.querySelectorAll('[data-view]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.classList.contains('on')));
    });
  };
  demo.querySelectorAll('[data-view]').forEach(button => {
    button.addEventListener('click', () => requestAnimationFrame(syncViewPressed));
  });
  const applyInitialView = () => {
    if (defaultViewApplied || !demo.classList.contains('ff-ready')) return;
    defaultViewApplied = true;
    const button = demo.querySelector('[data-view="2d"]');
    if (button) button.click();
    syncViewPressed();
    viewObserver.disconnect();
  };
  const viewObserver = new MutationObserver(applyInitialView);
  viewObserver.observe(demo, { attributes: true, attributeFilter: ['class'] });
  applyInitialView();
}

if (demo && 'IntersectionObserver' in window) {
  new IntersectionObserver((es, io) => { if (es[0].isIntersecting) { load(); io.disconnect(); } }, { rootMargin: '900px' }).observe(demo);
} else {
  load();
}

const q = document.getElementById('q');
if (q) {
  const wake = async () => {
    q.removeEventListener('focus', wake);
    q.removeEventListener('input', wake);
    if (await load()) q.dispatchEvent(new Event('input'));
  };
  q.addEventListener('focus', wake, { once: true });
  q.addEventListener('input', wake, { once: true });
}

document.querySelectorAll('[data-demo-trace]').forEach(btn => btn.addEventListener('click', function first(e) {
  if (btn.dataset.ffReady) return;
  e.preventDefault(); e.stopImmediatePropagation();
  if (btn.disabled) return;
  btn.disabled = true;
  load().then(ready => {
    btn.disabled = false;
    if (!ready) {
      demo?.scrollIntoView({block: 'center', behavior: 'instant'});
      return;
    }
    btn.dataset.ffReady = '1';
    btn.removeEventListener('click', first, true);
    btn.click();
  });
}, true));
