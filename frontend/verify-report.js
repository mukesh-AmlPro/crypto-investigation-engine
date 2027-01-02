// AMLPro public report verification (S8.10, S8.19.14, S7.21.18): by report number, by the file itself, or by the signed JSON export.
'use strict';
(function () {
  const $ = id => document.getElementById(id), MAX = 20 * 1024 * 1024;
  const show = (box, text, ok) => { const m = $(box); m.hidden = false; m.className = 'msg ' + (ok ? 'ok' : 'err'); m.textContent = text; };
  const day = t => String(t || '').slice(0, 16).replace('T', ' ') + ' UTC';
  fetch('/api/v1/public/report-keys', {credentials: 'omit'}).then(r => r.json()).then(d => {
    $('vKeys').textContent = (d.keys || []).length ? d.keys.map(k => `${k.key_id} (${k.status}): ${k.public_key}`).join('\n') : d.note;
    $('vKeys').style.whiteSpace = 'pre-wrap';
  }).catch(() => { $('vKeys').textContent = 'Keys could not be loaded.'; });

  // What the server knows about an issued report. It never says what the report is about.
  function words(d, file) {
    const signed = d.signature_valid === true ? 'The digital signature is valid.' : d.signature_valid === false ? 'The digital signature is not valid.' : 'It carries no digital signature.';
    return (file ? `Genuine and unchanged: this file is the ${d.product} ${d.report_id}, issued by AMLPro on ${day(d.issued_at)}.` : `AMLPro issued the ${d.product} ${d.report_id} on ${day(d.issued_at)}. To see that your file is unchanged, check the file as well.`) +
      ` ${signed}${d.newer_version ? ' A newer version of this report exists.' : ''} ${d.note}`;
  }

  async function ask(box, path, file) {
    try {
      const r = await fetch(path, {credentials: 'omit'}), d = await r.json();
      if (r.ok) return show(box, words(d, file), d.signature_valid !== false);
      show(box, typeof d.detail === 'string' ? d.detail : 'This is not the number of an AMLPro report.', false);
    } catch { show(box, 'Could not reach AMLPro. Please try again.', false); }
  }

  function byNumber() {
    const number = $('vNumber').value.trim().toUpperCase();
    if (!/^[A-Z]{3}-[0-9A-F]{12}(-V\d{1,3})?$/.test(number)) return show('vNumberMsg', 'A report number looks like QSR-0123456789AB.', false);
    return ask('vNumberMsg', '/api/v1/public/issued-report/' + number);
  }

  // S8.19.14: the whole export is checked, so the content hash is recomputed from the report itself.
  async function byExport(text) {
    try {
      const r = await fetch('/api/v1/public/report-verify-document', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'}, body: text});
      const d = await r.json();
      if (!r.ok) return show('vMsg', typeof d.detail === 'string' ? d.detail : 'This file is not an AMLPro report export.', false);
      const hash = ` Content SHA-256 recomputed: ${d.recomputed_content_sha256}.`;
      if (d.verdict === 'authentic') {
        const s = d.signature || {};
        const kind = d.document_type === 'evidence_manifest' ? 'evidence manifest' : 'report';
        return show('vMsg', `Authentic ${kind}: the content matches its hash and the signature is valid (${s.key_status || 'unknown'} key). ${s.issued_record ? 'AMLPro has a record of issuing this report.' : 'This server has no issue record for it (it may come from another AMLPro deployment).'} ${d.note}${hash}`, true);
      }
      show('vMsg', d.note + hash, false);
    } catch { show('vMsg', 'Could not reach AMLPro. Please try again.', false); }
  }

  async function byFile() {
    const f = $('vFile').files[0];
    if (!f) return;
    if (f.size > MAX) return show('vMsg', 'This file is larger than any AMLPro report.', false);
    if (/\.json$/i.test(f.name) || f.type === 'application/json') {
      const text = await f.text();
      try { JSON.parse(text); } catch { return show('vMsg', 'This file is not a JSON report export.', false); }
      return byExport(text);
    }
    const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', await f.arrayBuffer()))].map(b => b.toString(16).padStart(2, '0')).join('');
    return ask('vMsg', '/api/v1/public/issued-file/' + digest, true);
  }

  $('vForm').addEventListener('submit', ev => { ev.preventDefault(); byNumber(); });
  $('vFile').addEventListener('change', byFile);
  const fromCode = () => { const n = decodeURIComponent(location.hash.slice(1)); if (n) { $('vNumber').value = n.slice(0, 24); byNumber(); } };
  window.addEventListener('hashchange', fromCode);
  fromCode();
})();
