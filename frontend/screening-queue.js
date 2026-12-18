// AMLPro S7.21.13: risk-ranked screening queue. Lists the investigator's saved screenings in the server's order;
// it never scores or re-orders anything in the browser.
'use strict';
(function () {
  const PAGE = 50;
  const e = v => escapeHtml(String(v ?? ''));
  const el = id => document.getElementById(id);
  const STYLES = {'Official Sanctions Match': 'b-bad', 'Verified Illicit Attribution': 'b-bad', 'High-Risk Exposure': 'b-bad',
    'No Direct Match Found': 'b-ok'};
  const STATES = {needs_review: ['Needs review', 'b-warn'], escalated: ['Escalated', 'b-bad'], reviewed: ['Reviewed', ''],
    no_finding: ['No finding recorded', '']};
  const DECISIONS = {confirm: 'Confirmed', reject: 'Rejected', escalate: 'Escalated'};
  let items = [], offset = 0, version = 0;

  function countsText(c) {
    if (!c) return '';
    return `${Number(c.needs_review)} need review · ${Number(c.escalated)} escalated · ${Number(c.reviewed)} reviewed · ` +
      `${Number(c.no_finding)} with no finding recorded`;
  }

  function notes(x) {
    const out = [];
    if (x.new_evidence_since_review) out.push('New evidence since the last review.');
    if (x.kept_from_earlier_screening) out.push(`Result kept from the screening on ${fmtTime(x.result_from)}: the latest screening did not check transactions.`);
    else if (!x.last_screening_complete) out.push('Transactions were not checked in the latest screening.');
    if (x.earlier_more_serious_result) out.push(`Earlier result: ${x.earlier_more_serious_result.status} (${fmtTime(x.earlier_more_serious_result.screened_at)}).`);
    return out;
  }

  function queueHtml(list, state) {
    if (!Array.isArray(list)) return '<div class="message error">The queue response was not valid. Try again.</div>';
    if (!list.length) {
      return '<p class="hint">' + (state === 'reviewed' ? 'No reviewed addresses.' : state === 'all' ? 'No saved screenings yet. Screen an address above.'
        : 'Nothing is waiting for review. This covers only addresses you have screened here.') + '</p>';
    }
    return '<div class="tablewrap"><table><thead><tr><th>Address</th><th>Result</th><th>Why</th><th>Review</th><th>Waiting since</th><th>Actions</th></tr></thead><tbody>' +
      list.map((x, i) => {
        const [label, style] = STATES[x.state] || ['State unavailable', 'b-warn'];
        const r = x.last_review;
        return `<tr><td>${addrLink(x.network, x.address)}<br><span class="hint">${e(x.network)}</span></td>` +
          `<td><span class="badge ${STYLES[x.status] || 'b-warn'}">${e(x.status)}</span></td>` +
          `<td>${e((x.reasons || []).join(' '))}${notes(x).map(n => `<br><span class="hint">${e(n)}</span>`).join('')}</td>` +
          `<td><span class="badge ${style}">${e(label)}</span>${r ? `<br><span class="hint">${e(DECISIONS[r.decision] || r.decision)} by ${e(r.analyst_email)}, ${e(fmtTime(r.created_at))}</span>` : ''}</td>` +
          `<td>${x.state === 'no_finding' ? '—' : e(fmtTime(x.waiting_since))}</td>` +
          `<td><button class="btn secondary sm" type="button" data-sq-review="${i}">Review</button> ` +
          `<button class="btn secondary sm" type="button" data-sq-again="${i}">Screen again</button>` +
          (x.result_id ? ` <button class="btn secondary sm" type="button" data-sq-case="${i}">Add to case</button>` : '') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }

  async function load(start) {
    const mine = ++version, state = el('sqState').value;
    offset = start;
    try {
      const d = await api(`/api/v1/intel/screen/queue?state=${encodeURIComponent(state)}&limit=${PAGE}&offset=${offset}`);
      if (mine !== version) return;
      items = Array.isArray(d.items) ? d.items : [];
      el('sqCounts').textContent = countsText(d.counts);
      el('sqList').innerHTML = queueHtml(d.items, state);
      el('sqNote').textContent = `${d.ordering || ''} ${d.note || ''}`.trim();
      el('sqPage').textContent = d.total > PAGE ? `${offset + 1}–${offset + items.length} of ${d.total}` : '';
      el('sqPrev').classList.toggle('hidden', offset === 0);
      el('sqNext').classList.toggle('hidden', offset + items.length >= d.total);
    } catch (err) {
      if (mine !== version) return;
      items = [];
      el('sqCounts').textContent = '';
      el('sqList').innerHTML = `<div class="message error">${e(err.message)}</div>`;
    }
  }

  function clear() {
    version++;
    items = [];
    for (const id of ['sqList', 'sqReview']) el(id).innerHTML = '';
    for (const id of ['sqCounts', 'sqPage', 'sqNote']) el(id).textContent = '';
    for (const id of ['sqPrev', 'sqNext']) el(id).classList.toggle('hidden', true);
  }

  function review(x) {
    const host = el('sqReview');
    host.innerHTML = `<p><b>Review ${addrLink(x.network, x.address, x.address)}</b> <span class="hint">${e(x.network)} · ${e(x.status)}</span></p>`;
    globalThis.screeningDispositions.mount(host, {network: x.network, subject_type: 'address', subject_id: x.address});
    host.scrollIntoView({block: 'nearest'});
    host.querySelector('select')?.focus();
  }

  function toCase(x) {
    const host = el('sqReview');
    globalThis.screeningCase?.mount(host, {kind: 'address', screening_id: x.result_id,
      title: `Add the saved ${x.status} result for ${x.address} (${x.network}) to a case`});
    host.scrollIntoView({block: 'nearest'});
  }

  function again(x) {
    el('scNet').value = x.network;
    el('scAddrs').value = x.address;
    el('scExposure').checked = true;
    el('scForm').scrollIntoView({block: 'start'});
    el('scGo').focus();
  }

  function install() {
    if (!el('sqCard')) return;
    el('sqState').addEventListener('change', () => load(0));
    el('sqRefresh').addEventListener('click', () => load(0));
    el('sqPrev').addEventListener('click', () => load(Math.max(0, offset - PAGE)));
    el('sqNext').addEventListener('click', () => load(offset + PAGE));
    el('sqList').addEventListener('click', ev => {
      const b = ev.target.closest('[data-sq-review],[data-sq-again],[data-sq-case]');
      if (!b) return;
      const x = items[Number(b.dataset.sqReview ?? b.dataset.sqAgain ?? b.dataset.sqCase)];
      if (x) (b.dataset.sqReview !== undefined ? review : b.dataset.sqCase !== undefined ? toCase : again)(x);
    });
    const onPage = () => { if ((location.hash || '').slice(1) === 'screen' && typeof signedInUser !== 'undefined' && signedInUser) load(0); };
    window.addEventListener('hashchange', onPage);
    // Fired after every sign-in: never leave the previous investigator's list on the page.
    window.addEventListener('amlpro:networks-ready', () => { clear(); onPage(); });
  }

  globalThis.screeningQueue = {queueHtml, countsText, notes, refresh: () => load(0)};
  document.addEventListener('DOMContentLoaded', install);
})();
