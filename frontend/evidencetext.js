// AMLPro S8.20: wallets, transactions and websites named in a chat export or text file kept as evidence.
'use strict';
(function () {
  const e = s => escapeHtml(s), FORMAT = {whatsapp: 'WhatsApp export', telegram: 'Telegram export', text: 'Text file'}, held = {};
  const link = c => c.kind === 'website' || c.networks.length !== 1 ? `<span class="mono">${e(c.reference)}</span>` : c.kind === 'wallet' ? addrLink(c.networks[0], c.reference, c.reference) : txLink(c.networks[0], c.reference);
  const place = (p, chat) => `<div class="hint"><b>${chat ? 'Message' : 'Line'} ${e(p.number)}</b>${p.time_as_written ? ' · ' + e(p.time_as_written) : ''}${p.sender_as_written ? ' · ' + e(p.sender_as_written) : ''}<br>${e(p.excerpt)}</div>`;

  globalThis.evidenceTextHtml = function (d) {
    const chat = d.format !== 'text', unit = chat ? 'messages' : 'lines';
    const head = `<p class="mt"><b>${e(FORMAT[d.format])}</b>, ${e(d.messages_read)} ${unit} read. SHA-256 checked: <span class="mono" style="word-break:break-all">${e(d.sha256)}</span></p>` +
      (d.messages_read < d.message_count ? `<p class="hint"><b>The file has ${e(d.message_count)} ${unit}; the rest was not read.</b></p>` : '');
    if (!d.candidates.length) return head + '<p>No wallet address, transaction hash or web link was recognised. An address that is misspelt or shown only in a picture is not found.</p>';
    const row = (c, i) => {
      const net = c.kind === 'website' ? '' : c.networks.length === 1 ? e(netName(c.networks[0])) :
        `<select class="field" data-ev-net="${i}" aria-label="Network of ${e(c.reference)}"><option value="">Choose network</option>${c.networks.map(n => `<option value="${e(n)}">${e(netName(n))}</option>`).join('')}</select>`;
      return [e(c.kind) + (net ? '<br>' + net : ''), `<span style="word-break:break-all">${link(c)}</span>`, c.places.map(p => place(p, chat)).join('') + (c.messages > c.places.length ? `<div class="hint">and ${e(c.messages - c.places.length)} more</div>` : ''),
        `<button class="btn secondary sm" type="button" data-ev-add="${i}">Add to case</button> <span data-ev-said="${i}" role="status"></span>`];
    };
    return head + `<div class="tablewrap">${table(['Kind', 'Named in the file', 'Where', ''], d.candidates.map(row))}</div>` +
      (d.mentions_not_listed ? `<p class="hint">Only the first ${e(d.candidates.length)} are listed; ${e(d.mentions_not_listed)} later mentions of others are not.</p>` : '') + `<p class="hint">${e(d.note)}</p>`;
  };

  globalThis.evidenceTextRequest = function (d, c, network) {
    const p = c.places[0], from = `Named in evidence file "${String(d.filename).slice(0, 120)}", ${d.format === 'text' ? 'line' : 'message'} ${p.number}${p.time_as_written ? ', ' + p.time_as_written : ''}. File SHA-256 ${d.sha256}.`;
    return c.kind === 'website' ? ['evidence', {evidence_type: 'URL', label: `Website named in evidence: ${c.reference}`.slice(0, 180), reference: c.reference, description: from}]
      : ['links', {kind: c.kind, network, reference: c.reference, note: from}];
  };

  document.addEventListener('DOMContentLoaded', () => {
    const list = $('evidenceFiles');
    if (!list) return;
    list.addEventListener('click', async ev => {
      const read = ev.target.closest('[data-ev-text]'), add = ev.target.closest('[data-ev-add]'), caseId = selectedCaseId;
      if (!caseId || !(read || add)) return;
      const path = `/api/v1/cases/${encodeURIComponent(caseId)}/`;
      if (read) {
        const id = read.dataset.evText, out = read.closest('.formrow').parentElement.querySelector('[data-ev-out]');
        read.disabled = true;
        try { const d = held[id] = await api(`${path}evidence/files/${encodeURIComponent(id)}/mentions`); out.innerHTML = globalThis.evidenceTextHtml(d); }
        catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
        finally { read.disabled = false; }
        return;
      }
      const out = add.closest('[data-ev-out]'), d = held[out.dataset.evOut], i = add.dataset.evAdd, c = d.candidates[i], said = out.querySelector(`[data-ev-said="${i}"]`);
      const network = c.networks.length === 1 ? c.networks[0] : out.querySelector(`[data-ev-net="${i}"]`)?.value;
      if (c.kind !== 'website' && !network) { said.textContent = 'Choose the network first.'; return; }
      add.disabled = true;
      try { const [to, body] = globalThis.evidenceTextRequest(d, c, network); await api(path + to, {method: 'POST', body: JSON.stringify(body)}); said.textContent = 'Added.'; }
      catch (err) { add.disabled = false; said.textContent = err.message; }
    });
  });
})();
