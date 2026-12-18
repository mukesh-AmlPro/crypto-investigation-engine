// AMLPro public report verification page (S8.10).
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const show = (text, ok) => { const m = $('vMsg'); m.hidden = false; m.className = 'msg ' + (ok ? 'ok' : 'err'); m.textContent = text; };
  fetch('/api/v1/public/report-keys', {credentials: 'omit'}).then(r => r.json()).then(d => {
    $('vKeys').textContent = (d.keys || []).length ? d.keys.map(k => `${k.key_id} (${k.status}): ${k.public_key}`).join('\n') : d.note;
    $('vKeys').style.whiteSpace = 'pre-wrap';
  }).catch(() => { $('vKeys').textContent = 'Keys could not be loaded.'; });
  $('vFile').addEventListener('change', async () => {
    const f = $('vFile').files[0];
    if (!f) return;
    let report;
    try { report = JSON.parse(await f.text()); } catch { return show('This file is not a JSON report export.', false); }
    const sig = report && report.signature;
    if (!sig || sig.status !== 'signed') return show('This report is not signed. It is hash-verifiable only: compare its content SHA-256 with the one the sender gave you.', false);
    if (sig.content_sha256 !== report.content_sha256 || sig.report_id !== report.report_id) return show('The signature block does not belong to this report content.', false);
    try {
      const r = await fetch('/api/v1/public/report-verify', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(sig)});
      const d = await r.json();
      if (!r.ok) return show('The signature block is malformed.', false);
      show(d.valid ? `Valid signature (key ${sig.key_id}, ${d.key_status}). ${d.issued_record ? 'AMLPro has a record of issuing this report.' : 'This server has no issue record for it (it may come from another AMLPro deployment).'} ${d.note}` : d.reason, d.valid);
    } catch { show('Could not reach AMLPro. Please try again.', false); }
  });
})();
