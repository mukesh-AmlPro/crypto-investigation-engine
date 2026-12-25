// AMLPro S8.20: wallets, transactions and websites named in a chat export or text file kept as evidence, two exports compared, and what a picture says about itself.
'use strict';
(function () {
  const e = s => escapeHtml(s), FORMAT = {whatsapp: 'WhatsApp export', telegram: 'Telegram export', text: 'Text file'}, held = {}, SHOWN = 24;
  const link = c => c.kind === 'website' || c.networks.length !== 1 ? `<span class="mono">${e(c.reference)}</span>` : c.kind === 'wallet' ? addrLink(c.networks[0], c.reference, c.reference) : txLink(c.networks[0], c.reference);
  // S8.20.04: what the file states about being made by a machine, and what a person can do about the doubt. Never a score.
  const originHtml = o => !o ? '' : `<h4>Made by a machine?</h4><p>${e(o.result)}</p>` + (o.stated.length ? `<ul>${o.stated.map(x => `<li>${e(x.where)}: ${e(x.says)}</li>`).join('')}</ul>` : '') +
    `<p class="hint">${e(o.uncertain)}</p><details><summary>What can lower the doubt</summary><ol>${o.steps.map(x => `<li>${e(x)}</li>`).join('')}</ol></details>`;
  const place = (p, chat) => `<div class="hint" title="Message fingerprint (SHA-256) ${e(p.fingerprint)}"><b>${chat ? 'Message' : 'Line'} ${e(p.number)}</b>${p.time_as_written ? ' · ' + e(p.time_as_written) : ''}${p.sender_as_written ? ' · ' + e(p.sender_as_written) : ''}<br>${e(p.excerpt)}</div>`;
  const cut = s => s.length > 22 ? s.slice(0, 11) + '…' + s.slice(-8) : s;

  // Messages on the left, what they name on the right. A line only says "named in this message".
  globalThis.evidenceTextGraph = function (d) {
    const right = d.candidates.slice(0, SHOWN), numbers = [...new Set(right.flatMap(c => c.places.map(p => p.number)))].sort((a, b) => a - b), left = numbers.slice(0, SHOWN);
    if (right.length < 2) return '';
    const y = i => 26 + i * 24, h = y(Math.max(left.length, right.length)), at = new Map(left.map((n, i) => [n, y(i)])), unit = d.format === 'text' ? 'Line' : 'Message';
    const lines = right.map((c, i) => c.places.filter(p => at.has(p.number)).map(p => `<line x1="100" y1="${at.get(p.number) - 4}" x2="300" y2="${y(i) - 4}" stroke="currentColor" stroke-opacity=".35"></line>`).join('')).join('');
    const cutOff = numbers.length > left.length || d.candidates.length > right.length || right.some(c => c.messages > c.places.length);
    return `<details class="mt"><summary>Picture of which message names what</summary><div class="tablewrap"><svg viewBox="0 0 560 ${h}" width="560" height="${h}" role="img" aria-label="${left.length} messages and the ${right.length} wallets, transactions and websites they name; the table lists the same" font-size="12" fill="currentColor">${lines}` +
      left.map((n, i) => `<text x="94" y="${y(i)}" text-anchor="end">${unit} ${e(n)}</text>`).join('') + right.map((c, i) => `<text x="306" y="${y(i)}">${e(c.kind)}: ${e(cut(c.reference))}</text>`).join('') +
      `</svg></div><p class="hint">A line means that the message names it. It does not show a payment or an owner.${cutOff ? ' Not everything fits in the picture; the table says how many messages name each one.' : ''}</p></details>`;
  };

  globalThis.evidenceTextHtml = function (d, others = []) {
    const chat = d.format !== 'text', unit = chat ? 'messages' : 'lines';
    const head = `<p class="mt"><b>${e(FORMAT[d.format])}</b>, ${e(d.messages_read)} ${unit} read. SHA-256 checked: <span class="mono" style="word-break:break-all">${e(d.sha256)}</span></p>` +
      (d.messages_read < d.message_count ? `<p class="hint"><b>The file has ${e(d.message_count)} ${unit}; the rest was not read.</b></p>` : '') +
      (chat && others.length ? `<div class="formrow"><select class="field" data-ev-other aria-label="Export to compare with">${others.map(o => `<option value="${e(o.id)}">${e(o.name)}</option>`).join('')}</select><button class="btn secondary" type="button" data-ev-compare>Compare with this export</button></div><div data-ev-compared aria-live="polite"></div>` : '');
    if (!d.candidates.length) return head + '<p>No wallet address, transaction hash or web link was recognised. An address that is misspelt or shown only in a picture is not found; a picture file has its own button "Read text in this picture".</p>';
    const row = (c, i) => {
      const net = c.kind === 'website' ? '' : c.networks.length === 1 ? e(netName(c.networks[0])) :
        `<select class="field" data-ev-net="${i}" aria-label="Network of ${e(c.reference)}"><option value="">Choose network</option>${c.networks.map(n => `<option value="${e(n)}">${e(netName(n))}</option>`).join('')}</select>`;
      return [e(c.kind) + (net ? '<br>' + net : ''), `<span style="word-break:break-all">${link(c)}</span>`, c.places.map(p => place(p, chat)).join('') + (c.messages > c.places.length ? `<div class="hint">and ${e(c.messages - c.places.length)} more</div>` : ''),
        `<button class="btn secondary sm" type="button" data-ev-add="${i}">Add to case</button> ${c.kind === 'transaction' ? `<button class="btn secondary sm" type="button" data-ev-check="${i}" title="Uses one transaction search">Check on chain</button> ` : ''}<span data-ev-said="${i}" role="status"></span>`];
    };
    return head + `<div class="tablewrap">${table(['Kind', 'Named in the file', 'Where', ''], d.candidates.map(row))}</div>` +
      (d.mentions_not_listed ? `<p class="hint">Only the first ${e(d.candidates.length)} are listed; ${e(d.mentions_not_listed)} later mentions of others are not.</p>` : '') + globalThis.evidenceTextGraph(d) + `<p class="hint">${e(d.note)}</p>`;
  };

  // What a node has for a named transaction, beside the wallets that the same file names.
  globalThis.evidenceTextChecked = function (d, tx) {
    const named = new Map(d.candidates.filter(c => c.kind === 'wallet').map(c => [c.reference.startsWith('0x') ? c.reference.toLowerCase() : c.reference, c.reference]));
    const seen = [...new Set([tx.from, tx.to, ...tx.transfers.flatMap(t => [t.from_address, t.to_address])].filter(Boolean).map(a => named.get(a.startsWith('0x') ? a.toLowerCase() : a)).filter(Boolean))];
    const more = tx.transfer_count > tx.transfers.length;
    return `On chain: ${tx.status || 'status not given'}${tx.timestamp ? ', ' + String(tx.timestamp).slice(0, 16).replace('T', ' ') + ' UTC' : ', no time given'}. ` +
      (seen.length ? `Wallets of this file in it: ${seen.join(', ')}.` : `No wallet of this file is in ${more ? 'its first ' + tx.transfers.length + ' transfers' : 'it'}.`) + ' Not screened.';
  };

  globalThis.evidenceTextRequest = function (d, c, network, checked) {
    const p = c.places[0], from = `Named in evidence file "${String(d.filename).slice(0, 120)}", ${d.format === 'text' ? 'line' : 'message'} ${p.number}${p.time_as_written ? ', ' + p.time_as_written : ''}. File SHA-256 ${d.sha256}. Message fingerprint ${p.fingerprint}.${checked ? ' ' + checked : ''}`.slice(0, 1000);
    return c.kind === 'website' ? ['evidence', {evidence_type: 'URL', label: `Website named in evidence: ${c.reference}`.slice(0, 180), reference: c.reference, description: from}]
      : ['links', {kind: c.kind, network, reference: c.reference, note: from}];
  };

  globalThis.evidenceCompareHtml = function (d) {
    const text = m => `<b>${e(m.number)}</b> ${e(m.excerpt)}`, who = m => `${e(m.time_as_written || 'no time')}<br><span class="hint">${e(m.sender_as_written || '')}</span>`;
    const side = (part, name, other) => !part.count ? '' : `<h4 class="mt">Only in ${e(name)}: ${e(part.count)}</h4><p class="hint">${e(part.inside_shared_part)} of them lie between messages that both exports have; the others come before or after.</p><div class="tablewrap">` +
      table(['Time and sender', 'Message', ''], part.messages.map(m => [who(m), text(m), m.inside_shared_part ? `missing in ${e(other)}` : '<span class="hint">before or after the shared part</span>'])) + '</div>' + (part.count > part.messages.length ? `<p class="hint">${e(part.count - part.messages.length)} more are not shown.</p>` : '');
    const a = d.first.filename, b = d.second.filename;
    return `<p class="mt"><b>${e(d.same)} messages are the same.</b> ${e(a)} has ${e(d.first_count)}, ${e(b)} has ${e(d.second_count)}.</p>` +
      (!d.same && !d.changed_count ? '<p class="notice">Nothing matches, so these may be different chats, or the two phones write times and names differently. The lists below then mean nothing.</p>' : '') +
      (d.changed_count ? `<h4>Same time and sender, other text: ${e(d.changed_count)}</h4><div class="tablewrap">${table(['Time and sender', a, b], d.changed.map(c => [who(c), text(c.first), text(c.second)]))}</div>` + (d.changed_count > d.changed.length ? `<p class="hint">${e(d.changed_count - d.changed.length)} more are not shown.</p>` : '') : '') +
      side(d.only_first, a, b) + side(d.only_second, b, a) + `<p class="hint">${e(d.note)}</p>`;
  };

  globalThis.evidenceMediaHtml = function (d) {
    const rows = d.entries.map(x => [e(x.name), e(x.value)]);
    if (d.place) rows.push(['Place (as written)', `${e(d.place.latitude)}, ${e(d.place.longitude)}`]);
    if (d.place_unreadable) rows.push(['Place', 'present, but not readable']);
    return `<p class="mt"><b>${e(d.format)} picture</b>, ${e(d.width)} × ${e(d.height)} pixels. SHA-256 checked: <span class="mono" style="word-break:break-all">${e(d.sha256)}</span></p>` +
      (rows.length ? `<div class="tablewrap">${table(['Written in the file', 'Value'], rows)}</div>` : '<p>The file holds no camera, software, time or place entries.</p>') + d.not_read.map(x => `<p class="notice">${e(x)}</p>`).join('') + originHtml(d.origin) + `<p class="hint">${e(d.note)}</p>`;
  };

  document.addEventListener('DOMContentLoaded', () => {
    const list = $('evidenceFiles');
    if (!list) return;
    list.addEventListener('click', async ev => {
      const on = name => ev.target.closest(`[data-ev-${name}]`), read = on('text') || on('media'), add = on('add'), check = on('check'), compare = on('compare'), button = read || add || check || compare, caseId = selectedCaseId;
      if (!caseId || !button) return;
      const path = `/api/v1/cases/${encodeURIComponent(caseId)}/`, file = id => `${path}evidence/files/${encodeURIComponent(id)}/`, error = err => `<div class="message error">${e(err.message)}</div>`;
      const busy = async work => { button.disabled = true; try { await work(); } finally { button.disabled = false; } };
      if (read) {
        const id = read.dataset.evText || read.dataset.evMedia, out = read.closest('.formrow').parentElement.querySelector('[data-ev-out]');
        const others = [...list.querySelectorAll('[data-ev-text]')].filter(b => b.dataset.evText !== id).map(b => ({id: b.dataset.evText, name: b.dataset.evName}));
        return busy(async () => {
          try { out.innerHTML = read.dataset.evMedia ? globalThis.evidenceMediaHtml(await api(file(id) + 'media')) : globalThis.evidenceTextHtml(held[id] = {...await api(file(id) + 'mentions'), checked: {}}, others); }
          catch (err) { out.innerHTML = error(err); }
        });
      }
      const out = button.closest('[data-ev-out]'), d = held[out.dataset.evOut];
      if (compare) return busy(async () => {
        const at = out.querySelector('[data-ev-compared]');
        try { at.innerHTML = globalThis.evidenceCompareHtml(await api(`${file(out.dataset.evOut)}compare/${encodeURIComponent(out.querySelector('[data-ev-other]').value)}`)); }
        catch (err) { at.innerHTML = error(err); }
      });
      const i = add ? add.dataset.evAdd : check.dataset.evCheck, c = d.candidates[i], said = out.querySelector(`[data-ev-said="${i}"]`);
      const network = c.networks.length === 1 ? c.networks[0] : out.querySelector(`[data-ev-net="${i}"]`)?.value;
      if (c.kind !== 'website' && !network) { said.textContent = 'Choose the network first.'; return; }
      if (check) return busy(async () => {
        said.textContent = 'Checking…';
        try { d.checked[i + network] = said.textContent = globalThis.evidenceTextChecked(d, await api(`/api/v1/intel/tx/${encodeURIComponent(network)}/${encodeURIComponent(c.reference)}?preview=true`)); }
        catch (err) { said.textContent = `Not confirmed on ${netName(network)}: ${err.message} It can be on another network, or the source did not answer.`; }
      });
      add.disabled = true;
      try { const [to, body] = globalThis.evidenceTextRequest(d, c, network, d.checked[i + network]); await api(path + to, {method: 'POST', body: JSON.stringify(body)}); said.textContent = 'Added.'; }
      catch (err) { add.disabled = false; said.textContent = err.message; }
    });
  });
})();
