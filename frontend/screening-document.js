// AMLPro S7.21.12: find addresses in a document, review them, then put one network's addresses in the screening list.
// Nothing is screened here: the investigator still presses Screen.
'use strict';
(function () {
  const MAX_BYTES = 2 * 1024 * 1024;
  const e = v => escapeHtml(String(v ?? ''));
  const el = id => document.getElementById(id);
  let found = null, version = 0;

  function networkCounts(addresses) {
    const counts = new Map();
    for (const a of addresses) for (const n of a.networks) counts.set(n, (counts.get(n) || 0) + 1);
    return [...counts].sort((a, b) => b[1] - a[1]);
  }

  function resultHtml(d, name) {
    const limits = (d.limits || []).map(x => `<div class="message error">${e(x)}</div>`).join('');
    const rejected = (d.rejected || []).length
      ? `<div class="message error"><b>${Number(d.rejected_total)} not usable:</b> check these in the document.<br>` +
        d.rejected.map(r => `${e(r.text)} (${e(r.location)}): ${e(r.reason)}`).join('<br>') + '</div>' : '';
    const coverage = `<p class="hint">${e(d.coverage)} ${e(d.note)}</p>`;
    if (!d.addresses.length) return `${limits}<p>No blockchain addresses were recognised in this document.</p>${rejected}${coverage}`;
    const options = networkCounts(d.addresses).map(([n, count]) =>
      `<option value="${e(n)}">${e(name(n))} (${count})</option>`).join('');
    return limits + `<p><b>${d.addresses.length}</b> ${d.addresses.length === 1 ? 'address' : 'different addresses'} found.</p>` +
      '<div class="formrow"><label class="hint" for="sdNet">Network to screen on</label>' +
      `<select class="field select" id="sdNet"><option value="">Choose a network</option>${options}</select>` +
      '<button class="btn secondary" type="button" id="sdUse">Use these addresses</button></div>' +
      '<p class="hint">One address can be valid on several networks. Choose the network the document is about; the document does not decide it.</p>' +
      '<div class="tablewrap"><table><thead><tr><th>Use</th><th>Address</th><th>Valid on</th><th>Found in</th></tr></thead><tbody>' +
      d.addresses.map((a, i) => `<tr><td><input type="checkbox" data-sd="${i}" aria-label="Use ${e(a.address)}"${a.could_be_transaction_hash ? '' : ' checked'}></td>` +
        `<td style="overflow-wrap:anywhere">${e(a.address)}${a.could_be_transaction_hash ? '<br><span class="badge b-warn">Could be a transaction hash</span>' : ''}</td>` +
        `<td>${e(a.networks.length > 3 ? `${a.networks.slice(0, 3).map(name).join(', ')} and ${a.networks.length - 3} more` : a.networks.map(name).join(', '))}</td>` +
        `<td>${e(a.locations.join(', '))}${a.occurrences > 1 ? ` <span class="hint">(${Number(a.occurrences)} times)</span>` : ''}</td></tr>`).join('') +
      `</tbody></table></div>${rejected}${coverage}`;
  }

  function chosen(addresses, network, ticked) {
    return addresses.filter((a, i) => ticked.has(i) && a.networks.includes(network)).map(a => a.address);
  }

  function say(text) { el('sdStatus').textContent = text; }
  function clear() {
    version++;
    found = null;
    el('sdFile').value = '';
    el('sdOk').checked = false;
    el('sdResult').innerHTML = '';
    say('');
  }

  async function read(ev) {
    ev.preventDefault();
    const file = el('sdFile').files?.[0], mine = ++version;
    found = null;
    el('sdResult').innerHTML = '';
    if (!file) return say('Choose a document first.');
    if (!el('sdOk').checked) return say('Confirm that you are authorised to use this document.');
    if (file.size > MAX_BYTES) return say('Choose a document no larger than 2 MB.');
    say('Reading document…');
    const body = new FormData();
    body.append('file', file);
    body.append('authorised', 'true');
    el('sdGo').disabled = true;
    try {
      const d = await api('/api/v1/intel/screen/document', {method: 'POST', body});
      if (mine !== version) return;
      if (!Array.isArray(d.addresses)) throw new Error('The response was not valid. Try again.');
      found = d;
      el('sdResult').innerHTML = resultHtml(d, netName);
      say('');
    } catch (err) {
      if (mine === version) say(err.message);
    } finally { el('sdGo').disabled = false; }
  }

  function use() {
    const network = el('sdNet').value;
    if (!found || !network) return say('Choose a network first.');
    const ticked = new Set([...el('sdResult').querySelectorAll('[data-sd]')].filter(b => b.checked).map(b => Number(b.dataset.sd)));
    const list = chosen(found.addresses, network, ticked);
    if (!list.length) return say('No ticked address is valid on that network.');
    el('scNet').value = network;
    if (el('scNet').value !== network) return say('That network is not available for screening.');
    el('scAddrs').value = list.join('\n');
    say(`${list.length} ${list.length === 1 ? 'address' : 'addresses'} added to the screening list. Screening uses one wallet search for each.`);
    el('scForm').scrollIntoView({block: 'start'});
    el('scGo').focus();
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('sdForm')) return;
    el('sdForm').addEventListener('submit', read);
    el('sdResult').addEventListener('click', ev => { if (ev.target.closest('#sdUse')) use(); });
    // Fired after every sign-in: never leave the previous investigator's document on the page.
    window.addEventListener('amlpro:networks-ready', clear);
  });
  globalThis.screeningDocument = {resultHtml, chosen, networkCounts};
})();
