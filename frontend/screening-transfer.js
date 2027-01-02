// AMLPro S7.21.03 / S7.21.04: deposit (source of funds) and withdrawal (destination) screening on the Screening page.
// The server decides the result and whether a review is needed; the browser only sends the form and shows the answer.
'use strict';
(function () {
  const e = v => escapeHtml(String(v ?? ''));
  const el = id => document.getElementById(id);
  const STYLE = {'Official Sanctions Match': 'b-bad', 'Verified Illicit Attribution': 'b-bad', 'High-Risk Exposure': 'b-bad',
    'Suspicious / Under Review': 'b-warn', 'Insufficient Data': 'b-warn', 'No Direct Match Found': 'b-ok'};

  function badge(status) {
    const known = Object.prototype.hasOwnProperty.call(STYLE, status);
    return `<span class="badge ${known ? STYLE[status] : 'b-warn'}">${e(known ? status : 'Unrecognized result: ' + status)}</span>`;
  }

  function link(kind, net, value) {
    const fn = kind === 'tx' ? globalThis.txLink : globalThis.addrLink;
    return typeof fn === 'function' ? fn(net, value, value) : e(value);
  }

  // S7.23: the Travel Rule reference for the policy's jurisdiction. Reference only; it never changes the result.
  function travelRuleHtml(t) {
    if (!t || typeof t !== 'object') return '';
    const src = (Array.isArray(t.sources) ? t.sources : []).map(s => {
      const url = String(s && s.url || '');
      const title = e(s && s.title || url);
      const checked = s && s.checked ? ` (checked ${e(s.checked)})` : ' (not read by AMLPro)';
      return /^https:\/\//.test(url) ? `<li><a href="${e(url)}" target="_blank" rel="noopener noreferrer">${title}</a>${checked}</li>`
        : `<li>${title}${checked}</li>`;
    }).join('');
    const th = t.threshold && t.threshold.verified === true && t.threshold.amount != null
      ? `Amount threshold: ${e(Number(t.threshold.amount).toLocaleString('en-US'))} ${e(t.threshold.currency)}.`
      : 'No amount threshold is stated here.';
    const notes = (Array.isArray(t.status_notes) ? t.status_notes : []).map(n => `<li>${e(n)}</li>`).join('');
    return `<details class="mt"><summary>Travel Rule reference: ${e(t.name)}</summary>` +
      `<p class="hint">${e(t.rule)}</p><p class="hint">${th}</p>` +
      (t.self_hosted ? `<p class="hint">Self-hosted addresses: ${e(t.self_hosted)}</p>` : '') +
      (notes ? `<ul class="hint">${notes}</ul>` : '') +
      (src ? `<p class="hint">Sources (reviewed ${e(t.reviewed)}):</p><ul class="hint">${src}</ul>` : '') +
      `<p class="hint">${e(t.note)}</p></details>`;
  }

  function resultHtml(d) {
    const o = d.overall || {};
    const review = o.review_required === false
      ? `<span class="badge b-ok">No review required</span>` : `<span class="badge b-warn">Review required</span>`;
    const reasons = (o.reasons || []).concat(o.review_reasons || []);
    const received = (d.received || []).map(r => `${r.amount == null ? 'unknown amount' : e(r.amount)} ${e(r.asset)}`).join(', ');
    const rows = (d.results || []).map(r => `<tr><td>${link('addr', d.network, r.address)}</td><td>${badge(r.status)}</td>` +
      `<td>${e((r.reasons || []).concat(r.data_gaps || []).join(' '))}</td></tr>`).join('');
    return `<p><b>${d.direction === 'deposit' ? 'Deposit' : 'Withdrawal'} result:</b> ${badge(o.status)} ${review}</p>` +
      `<p><b>${e(o.action || '')}</b></p>` +
      (d.check && globalThis.screeningCheck ? `<p class="hint">Score of ${link('addr', d.network, d.check.address)}${d.check.one_of > 1 ? ', the sender with the most serious result of ' + e(d.check.one_of) : ''}</p>` +
        globalThis.screeningCheck.wallet(d.check, d.direction, d.saved && d.saved.id, h => link('tx', d.network, h)) : '') +
      (reasons.length ? `<p class="hint">${e(reasons.join(' '))}</p>` : '') +
      (d.direction === 'deposit' ? `<p class="hint">${link('tx', d.network, d.tx_hash)} · received by ${link('addr', d.network, d.address)}` +
        `${received ? ': ' + received : ''} · ${e(d.senders_found)} sender(s) found` +
        `${d.senders_truncated ? ' · <span class="badge b-warn">Sender limit reached</span>' : ''}</p>` : '') +
      (rows ? `<table><thead><tr><th>${d.direction === 'deposit' ? 'Sender' : 'Destination'}</th><th>Screening result</th>` +
        `<th>Reason</th></tr></thead><tbody>${rows}</tbody></table>` : '<p class="hint">No address could be screened.</p>') +
      (o.policy_version != null ? `<p class="hint">Review policy version ${e(o.policy_version)} (${e(o.policy_jurisdiction || '')})</p>` : '') +
      `<p class="hint"><b>Scope:</b> ${e(d.scope)}</p><p class="hint">${e(d.note)}</p>` + travelRuleHtml(d.travel_rule) +
      (d.saved && d.saved.status !== 'saved' ? `<div class="message error">${e(d.saved.warning || 'Not saved.')}</div>` : '');
  }

  function savedSources(item) {
    const rows = Array.isArray(item.screened) ? item.screened : [];
    if (!rows.length) return '';
    return '<details><summary>Saved sanctions evidence</summary><ul>' + rows.map(row => {
      const snapshot = Object.hasOwn(row, 'ofac_snapshot_id')
        ? (row.ofac_snapshot_id || 'unavailable') : 'not recorded per address';
      const sources = Array.isArray(row.match_sources) ? row.match_sources.map(e).join(' · ') : '';
      return `<li>${e(row.address)} · OFAC snapshot: ${e(snapshot)}${sources ? ' · ' + sources : ''}</li>`;
    }).join('') + '</ul></details>';
  }

  function historyHtml(h) {
    if (!h || !Array.isArray(h.items)) return '<p class="hint">Your earlier deposit and withdrawal screenings could not be loaded.</p>';
    if (!h.items.length) return '<p class="hint">No saved deposit or withdrawal screenings yet.</p>';
    return '<p><b>Your recent deposit and withdrawal screenings</b></p><ul>' + h.items.map(i =>
      `<li>${e(fmtTime(i.screened_at))} · ${e(i.direction)} · ${e(i.network)} · ${e(i.address)} · ${badge(i.status)}` +
      `${i.review_required ? ' · <span class="badge b-warn">Review required</span>' : ''}${savedSources(i)}</li>`).join('') + '</ul>' +
      (h.truncated ? '<p class="hint">Only the most recent screenings are listed.</p>' : '');
  }

  function payload(direction, network, txHash, address) {
    return direction === 'deposit' ? {network, tx_hash: txHash, deposit_address: address} : {network, address};
  }

  async function refreshHistory() {
    if (!el('stHistory')) return;
    let h = null;
    try { h = await api('/api/v1/intel/screen/transfer/history?limit=10'); } catch { /* shown as unavailable */ }
    el('stHistory').innerHTML = historyHtml(h);
  }

  function syncDirection() {
    const deposit = el('stDir').value === 'deposit';
    el('stTx').classList.toggle('hidden', !deposit);
    el('stTx').required = deposit;
    el('stAddr').placeholder = deposit ? 'Your deposit (receiving) address' : 'Withdrawal destination address';
    el('stGo').textContent = deposit ? 'Screen deposit' : 'Screen withdrawal';
  }

  async function submit(ev) {
    ev.preventDefault();
    const direction = el('stDir').value, button = el('stGo');
    button.disabled = true;
    el('stResult').innerHTML = '<p class="hint">Screening…</p>';
    try {
      const d = await api(`/api/v1/intel/screen/${direction}`, {method: 'POST',
        body: JSON.stringify(payload(direction, el('stNet').value, el('stTx').value.trim(), el('stAddr').value.trim()))});
      el('stResult').innerHTML = resultHtml(d);
      if (d.saved && d.saved.status === 'saved') globalThis.screeningReport?.mount(el('stResult'), {kind: d.direction, screening_id: d.saved.id});
      globalThis.screeningQueue?.refresh();
      refreshHistory();
    } catch (err) {
      el('stResult').innerHTML = `<div class="message error">${e(err.message)}</div>`;
    } finally {
      button.disabled = false;
    }
  }

  globalThis.screeningTransfer = {resultHtml, historyHtml, payload, travelRuleHtml};
  globalThis.travelRuleHtml = travelRuleHtml;
  if (typeof document === 'undefined' || !document.addEventListener) return;
  document.addEventListener('DOMContentLoaded', () => {
    if (!el('stForm')) return;
    el('stForm').addEventListener('submit', submit);
    el('stDir').addEventListener('change', syncDirection);
    syncDirection();
    const onPage = () => {
      if ((location.hash || '').slice(1) !== 'screen') return;
      if (!el('stNet').options.length && typeof fillNetworkSelect === 'function') fillNetworkSelect('stNet', false);
      refreshHistory();
    };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof NETS !== 'undefined' && NETS.length) { clearInterval(wait); onPage(); } }, 500);
  });
})();
