// Fills operator details on the legal page from deployment settings (GET /api/v1/public/site-info).
(function () {
  fetch('/api/v1/public/site-info', { headers: { Accept: 'application/json' } })
    .then(r => (r.ok ? r.json() : null))
    .then(info => {
      if (!info) return;
      if (info.operator_name) document.querySelectorAll('.op-name').forEach(el => { el.textContent = info.operator_name; });
      if (info.legal_approved) document.getElementById('draftNotice').classList.add('hidden');
      if (info.terms_version) document.getElementById('termsVersion').textContent = info.terms_version;
      if (info.operator_name || info.operator_address) {
        document.getElementById('operatorLine').textContent = [info.operator_name, info.operator_address].filter(Boolean).join(', ');
      }
      if (info.grievance_officer || info.grievance_email) {
        const g = document.getElementById('grievanceLine');
        g.textContent = 'Grievance officer: ' + (info.grievance_officer || 'the operator') + (info.grievance_email ? ' · ' : '');
        if (info.grievance_email) {
          const ga = document.createElement('a'); ga.href = 'mailto:' + info.grievance_email; ga.textContent = info.grievance_email; g.appendChild(ga);
        }
        g.appendChild(document.createTextNode('. We acknowledge within 24 hours where possible and resolve within 30 days.'));
      }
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
