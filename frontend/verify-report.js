// AMLPro public report verification page (S8.10; full-document check S8.19.14).
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const show = (text, ok) => { const m = $('vMsg'); m.hidden = false; m.className = 'msg ' + (ok ? 'ok' : 'err'); m.textContent = text; };
  fetch('/api/v1/public/report-keys', {credentials: 'omit'}).then(r => r.json()).then(d => {
    $('vKeys').textContent = (d.keys || []).length ? d.keys.map(k => `${k.key_id} (${k.status}): ${k.public_key}`).join('\n') : d.note;
    $('vKeys').style.whiteSpace = 'pre-wrap';
  }).catch(() => { $('vKeys').textContent = 'Keys could not be loaded.'; });
  const MAX = 5 * 1024 * 1024;
  $('vFile').addEventListener('change', async () => {
    const f = $('vFile').files[0];
    if (!f) return;
    if (f.size > MAX) return show('This file is larger than 5 MB, which is more than any AMLPro report export.', false);
    let text;
    try { text = await f.text(); JSON.parse(text); } catch { return show('This file is not a JSON report export.', false); }
    // S8.19.14: the whole export is checked, so the content hash is recomputed from the report itself.
    try {
      const r = await fetch('/api/v1/public/report-verify-document', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'}, body: text});
      const d = await r.json();
      if (!r.ok) return show(typeof d.detail === 'string' ? d.detail : 'This file is not an AMLPro report export.', false);
      const hash = ` Content SHA-256 recomputed: ${d.recomputed_content_sha256}.`;
      if (d.verdict === 'authentic') {
        const s = d.signature || {};
        const kind = d.document_type === 'evidence_manifest' ? 'evidence manifest' : 'report';
        return show(`Authentic ${kind}: the content matches its hash and the signature is valid (${s.key_status || 'unknown'} key). ${s.issued_record ? 'AMLPro has a record of issuing this report.' : 'This server has no issue record for it (it may come from another AMLPro deployment).'} ${d.note}${hash}`, true);
      }
      show(d.note + hash, false);
    } catch { show('Could not reach AMLPro. Please try again.', false); }
  });
})();
