// AMLPro S10.15.03: warning signs of recovery offers and a check against the bundled lists. "Not listed" is never shown as safe.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const signs = list => `<ul>${list.map(s => `<li><b>${e(s.title)}.</b> ${e(s.why)}</li>`).join('')}</ul>`;
  globalThis.recoverySignsHtml = signs;
  globalThis.recoveryCheckHtml = d => {
    const rows = [...d.websites.map(w => [w.website, w.listed ? '<b>On the phishing list</b>' : 'Not on the list. This does not mean that it is safe.']),
      ...d.wallets.map(w => [w.address, w.listed ? `<b>${e(w.label)}</b><br><span class="muted">${e(w.source)}</span>` : 'Not on the lists. This does not mean that it is safe.'])];
    return `<div class="${d.signs.length || rows.some((r, i) => r[1].startsWith('<b>')) ? 'msg err' : 'notice'}"><b>${e(d.summary)}</b></div>` + (d.signs.length ? '<h3>Warning signs in the text</h3>' + signs(d.signs) : '') +
      (rows.length ? `<table><caption>Websites and wallets in the text</caption><tbody>${rows.map(r => `<tr><td class="wrapany">${e(r[0])}</td><td>${r[1]}</td></tr>`).join('')}</tbody></table>` : '') +
      `<p class="muted wrapany">${e(d.note)} Website list: ${e(d.source.name)}, ${e(d.list_date)}, ${e(d.source.licence)}.</p>`;
  };
  const $ = id => document.getElementById(id);
  if (!$('rsForm')) return;
  fetch('/api/v1/public/recovery-scams', {credentials: 'omit'}).then(r => { if (!r.ok) throw new Error(); return r.json(); })
    .then(d => { $('rsSigns').innerHTML = signs(d.signs); $('rsDo').innerHTML = `<ol>${d.do.map(x => `<li>${e(x)}</li>`).join('')}</ol>`; })
    .catch(() => { $('rsSigns').textContent = 'The warning signs could not be loaded. The most important ones: a fee before any result, a promise of success, and a request for your recovery phrase.'; });
  $('rsText').addEventListener('input', () => { $('rsOut').innerHTML = ''; });
  $('rsForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const button = $('rsForm').querySelector('button');
    button.disabled = true;
    try {
      const r = await fetch('/api/v1/public/recovery-check', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({text: $('rsText').value})});
      if (!r.ok) throw new Error(r.status === 429 ? 'Too many checks. Wait a minute and try again.' : '');
      $('rsOut').innerHTML = globalThis.recoveryCheckHtml(await r.json());
    } catch (err) { $('rsOut').innerHTML = `<div class="msg err">The check did not work, so nothing is known about this offer. ${e(err.message)}</div>`; }
    finally { button.disabled = false; }
  });
})();
