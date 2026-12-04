// AMLPro optional light theme (master prompt section 8). Dark stays the default; the choice is remembered
// in this browser. Graph canvases keep a dark background so lines and risk colours keep their contrast.
'use strict';
(function () {
  const CSS = `
body.light{color-scheme:light;--bg:#f3f6fa;--panel:#ffffff;--panel2:#f7f9fc;--line:#d6dee9;--muted:#5b6b82;--text:#132033;background:var(--bg)}
body.light .side{background:#ffffff}body.light .nav a{color:#3b4b62}body.light .nav a.active,body.light .nav a:hover{background:#e6eef8;color:#0d1b2e}
body.light .navlabel,body.light .footer{color:#6b7a90}body.light .pill{color:#3b4b62}body.light .statnote{color:#5b6b82}
body.light .card,body.light .auth-card{background:#ffffff;box-shadow:0 4px 18px #1a2b4410}
body.light .field{background:#ffffff;color:#132033;border-color:#c4cfdd}
body.light .btn.secondary{background:#eef3f9;color:#1b2b42;border-color:#c4cfdd}
body.light .message{background:#f7f9fc;color:#3b4b62}body.light .message.error{color:#b3261e;border-color:#f0b4b0}body.light .message.success{color:#11795a;border-color:#a8dcc8}
body.light .tag,body.light .badge,body.light .b-Insufficient{background:#e7edf5;color:#34445a}
body.light .tag.live,body.light .b-Low,body.light .b-ok{background:#dff5ec;color:#0f6b4f}
body.light .tag.plan,body.light .b-Medium,body.light .b-warn{background:#fcf0d9;color:#8a5a00}
body.light .b-High{background:#fde6d8;color:#9a3f0a}body.light .b-Critical,body.light .b-bad{background:#fde2e6;color:#a1172f}
body.light th{color:#5b6b82}body.light td{color:#1f2f45;border-bottom-color:#e3e9f1}body.light .empty{color:#6b7a90}
body.light .notice{background:#fff7e6;color:#6b4a00}body.light .kv div,body.light .network{background:#f7f9fc}
body.light .ind{background:#f7f9fc}body.light .ind.on{background:#fff4e0;border-color:#e8c27a}body.light .ind p{color:#3b4b62}
body.light .auth-screen{background:var(--bg)}body.light #fcPanel,body.light #txDrawer{background:#ffffff;color:#132033}
body.light .fc-row{border-bottom-color:#e3e9f1}body.light .wstab{background:#ffffff}body.light #nodePanel{background:#fffffff2;color:#132033}
body.light .link{color:#0b6fa4}body.light a{color:#0b6fa4}`;
  const store = {get() { try { return localStorage.getItem('amlpro_theme'); } catch { return null; } },
                 set(v) { try { localStorage.setItem('amlpro_theme', v); } catch {} }};
  function apply(light) {
    document.body.classList.toggle('light', light);
    const b = document.getElementById('themeToggle');
    if (b) { b.textContent = light ? '☾' : '☀'; b.title = light ? 'Switch to dark theme' : 'Switch to light theme'; }
  }
  document.addEventListener('DOMContentLoaded', () => {
    const st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
    const top = document.querySelector('header.top .topright');
    if (top) top.insertAdjacentHTML('afterbegin', '<button class="btn secondary" type="button" id="themeToggle" style="padding:8px 11px" aria-label="Toggle light theme">☀</button>');
    apply(store.get() === 'light');
    document.getElementById('themeToggle')?.addEventListener('click', () => {
      const light = !document.body.classList.contains('light'); store.set(light ? 'light' : 'dark'); apply(light);
    });
  });
})();
