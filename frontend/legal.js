// Fills operator details on the legal page from deployment settings (GET /api/v1/public/site-info).
(function () {
  fetch('/api/v1/public/site-info', { headers: { Accept: 'application/json' } })
    .then(r => (r.ok ? r.json() : null))
    .then(info => {
      if (!info) return;
      if (info.operator_name) document.querySelectorAll('.op-name').forEach(el => { el.textContent = info.operator_name; });
      if (info.legal_approved) document.getElementById('draftNotice').classList.add('hidden');
      if (info.contact_email) {
        const line = document.getElementById('contactLine');
        line.textContent = 'Email: ';
        const a = document.createElement('a');
        a.href = 'mailto:' + info.contact_email;
        a.textContent = info.contact_email;
        line.appendChild(a);
      }
    })
    .catch(() => {});
})();
