// AMLPro: explains an unsigned EVM request before anyone signs it (S4.12). Never signs, sends or connects to a wallet.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const SEV = {critical: 'b-bad', high: 'b-bad', medium: 'b-warn', info: ''};
  const SEV_NAME = {critical: 'Critical', high: 'Serious', medium: 'Check', info: 'Note'};

  // Keys whose value is an address are links; every value is escaped.
  function evidenceHtml(net, ev) {
    return Object.entries(ev || {}).filter(([, v]) => v !== null && v !== '').map(([k, v]) => {
      const name = `<span class="hint">${e(k.replace(/_/g, ' '))}:</span> `;
      if (typeof v === 'string' && /^0x[0-9a-fA-F]{40}$/.test(v)) return name + addrLink(net, v, v);
      return name + `<span class="mono">${e(typeof v === 'object' ? JSON.stringify(v) : v)}</span>`;
    }).join('<br>');
  }

  function list(items) { return `<ul>${items.map(x => `<li style="overflow-wrap:anywhere">${x}</li>`).join('')}</ul>`; }

  function resultHtml(d) {
    const net = d.network, serious = d.counts.critical + d.counts.high;
    // Stacked, not a table: on a phone a wide table would hide the warning text.
    const findings = d.findings.map(f => `<div class="mt" style="overflow-wrap:anywhere"><span class="badge ${SEV[f.severity] || ''}">${e(SEV_NAME[f.severity] || f.severity)}</span> ` +
      `${e(f.text)}<details><summary>Show evidence</summary>${evidenceHtml(net, f.evidence)}</details></div>`);
    const calls = d.calls.map(c => [e(c.where), e(c.function || c.selector || '—'), c.contract ? addrLink(net, c.contract) : '—', e(c.status)]);
    const fields = ((d.typed_data || {}).fields || []).map(f => [e(f.name), e(f.type), `<span class="mono">${e(f.value)}</span>`]);
    return `<div class="message${serious ? ' error' : ''}"><strong>${e(d.summary)}</strong></div>` +
      `<h3 class="mt">What this request would do</h3>${d.effects.length ? list(d.effects.map(x => e(x.text))) : '<p class="hint">AMLPro could not decode any effect.</p>'}` +
      (findings.length ? `<h3 class="mt">Warnings and notes</h3>${findings.join('')}` : '') +
      (d.not_checked.length ? `<h3 class="mt">Not checked</h3>${list(d.not_checked.map(e))}` : '') +
      `<details class="mt"><summary>Technical details</summary>` +
      (calls.length ? `<div class="tablewrap">${table(['Part', 'Function', 'Contract', 'Decoding'], calls)}</div>` : '') +
      (fields.length ? `<div class="tablewrap">${table(['Field', 'Type', 'Value'], fields)}</div>` : '') + '</details>' +
      `<h3 class="mt">Limits</h3>${list(d.limits.map(e))}<p class="hint">${e(d.statement)} ${e(d.methodology)}</p>`;
  }

  // Empty fields are left out so that the server treats them as "not stated".
  function requestBody(v) {
    const body = {network: v.network}, expected = {};
    if (v.from) body.from_address = v.from;
    if (v.kind === 'typed') body.typed_data = v.typed;   // sent as text: parsing here would round large numbers
    else body.transaction = {...(v.to ? {to: v.to} : {}), value: v.value || '0', data: (v.data || '0x').replace(/\s+/g, '')};
    if (v.action) expected.action = v.action;
    if (v.recipient) expected.recipient = v.recipient;
    if (v.token) expected.token = v.token;
    if (v.max) expected.max_amount = v.max;
    if (v.decimals) expected.token_decimals = Number(v.decimals);
    if (Object.keys(expected).length) body.expected = expected;
    return body;
  }

  async function submit(ev) {
    ev.preventDefault();
    const out = $('spOut'), val = id => $(id).value.trim();
    out.innerHTML = '<div class="message">Reading the request…</div>';
    try {
      const d = await api('/api/v1/intel/signing-preview', {method: 'POST', body: JSON.stringify(requestBody({
        network: val('spNet'), kind: val('spKind'), from: val('spFrom'), to: val('spTo'), value: val('spValue'), data: val('spData'),
        typed: val('spTyped'), action: val('spAction'), recipient: val('spRecipient'), token: val('spToken'), max: val('spMax'),
        decimals: val('spDecimals')}))});
      out.innerHTML = resultHtml(d);
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  function showKind() {
    const typed = $('spKind').value === 'typed';
    $('spTx').classList.toggle('hidden', typed);
    $('spMsg').classList.toggle('hidden', !typed);
  }

  // The network list is loaded once by intel.js, which then announces it.
  function fillNetworks() {
    if (typeof NETS === 'undefined' || $('spNet').options.length) return;
    $('spNet').innerHTML = NETS.filter(n => n.family === 'EVM').map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join('');
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('spForm').addEventListener('submit', submit);
    $('spKind').addEventListener('change', showKind);
    window.addEventListener('amlpro:networks-ready', fillNetworks);
    showKind(); fillNetworks();
  });
  globalThis.signingPreview = {resultHtml, requestBody};
})();
