// AMLPro: read the transfers of a trace again from a second, independent source and show what agrees (roadmap S3.21).
'use strict';
(function () {
  const STATES = {CONFIRMED: 'Confirmed', DIFFERENT: 'Different', NOT_FOUND: 'Not known to the second source', UNAVAILABLE: 'No answer', NOT_CHECKABLE: 'Cannot be checked'};
  let current = null, run = 0;

  function request(trace) {
    const flagged = (trace.nodes || []).filter(n => n.flagged).map(n => n.address);
    const edges = (trace.edges || []).filter(x => x.from && x.to && x.tx_hash).slice(0, 3000).map(x => ({from: x.from, to: x.to, tx_hash: x.tx_hash,
      amount: x.amount == null ? null : String(x.amount), asset: x.asset || null, contract: x.contract || null, kind: x.kind || null, source: x.source || null, timestamp: x.timestamp || null, hop: x.hop || 1}));
    const priority = [...(trace.path_to_target || []), ...flagged].slice(0, 100);
    const histories = (trace.nodes || []).filter(n => Number.isInteger(n.transactions_read)).map(n => ({address: n.address, transactions_read: n.transactions_read, history_complete: n.history_complete ?? null}))
      .sort((a, b) => priority.includes(b.address) - priority.includes(a.address)).slice(0, 60);
    const received = trace.received_reads || [];
    return {network: trace.network, edges, priority, ...(histories.length ? {histories} : {}), ...(received.length ? {received} : {})};
  }

  const HISTORY = {ALL_READ: ['b-ok', 'All read'], PARTIAL: ['b-warn', 'Partly read'], MISSING: ['b-bad', 'May be missing'], NOT_COMPARABLE: ['b-warn', 'Cannot compare'], UNAVAILABLE: ['b-warn', 'No answer']};
  function renderHistories(h, network) {
    if (!h) return '<p class="hint">The number of transactions of each wallet was not compared with a second source.</p>';
    const all = h.results.filter(r => r.state === 'ALL_READ').length, rest = h.wallets_in_trace - h.wallets_checked;
    return `<h4>Did the trace miss anything?</h4><p>${h.counts === 'sent' ? `For ${esc(all)} of ${esc(h.wallets_checked)} checked wallets every sent transaction was read` : `${esc(all)} of ${esc(h.wallets_checked)} checked wallets were read in full`}, by the count of ${esc(h.second_source)}.${rest > 0 ? ` ${esc(rest)} more wallets were not checked.` : ''}</p>` +
      '<div class="tablewrap">' + table(['Wallet', 'Result'], h.results.map(r => [addrLink(network, r.address),
        `<span class="badge ${(HISTORY[r.state] || HISTORY.UNAVAILABLE)[0]}">${esc((HISTORY[r.state] || HISTORY.UNAVAILABLE)[1])}</span><br>${esc(r.detail)}`])) + `</div><p class="hint">${esc(h.note)}</p>`;
  }

  const RECEIVED = {SAME: ['b-ok', 'Same'], MISSING: ['b-bad', 'Missing from the trace'], EXTRA: ['b-bad', 'Extra in the trace'], PARTIAL: ['b-warn', 'Same, but only partly read'], NOT_CHECKABLE: ['b-warn', 'Cannot be checked']};
  const NATIVE = {SAME: ['b-ok', 'Balance agrees'], DIFFERENT: ['b-bad', 'Balance differs'], NOT_CHECKED: ['b-warn', 'Coin not checked']};
  const mark = (map, state, other) => { const [css, text] = map[state] || map[other]; return `<span class="badge ${css}">${esc(text)}</span>`; };
  const count = (n, one) => `${esc(n)} ${one}${n === 1 ? '' : 's'}`;
  function receivedCell(r, network) {
    const list = (rows, total, title) => rows && rows.length ? `<details><summary>${esc(title)}: ${esc(total)}</summary><ul>` + rows.map(x =>
      `<li>${x.asset === undefined ? '' : esc(`${x.amount ?? 'unknown amount'} ${x.asset || 'token without a name'}`) + (x.possible_fake ? ' (possible fake token)' : '') + ' · '}from ${addrLink(network, x.from)}<br>${txLink(network, x.tx_hash)}</li>`).join('') +
      (total > rows.length ? `<li>${esc(total - rows.length)} more are not listed.</li>` : '') + '</ul></details>' : '';
    const facts = r.blocks_searched ? [`${count(r.same, 'received token transfer')} the same in both.`,
      r.blocks_searched < r.blocks_in_range ? `${esc(r.blocks_searched.toLocaleString('en'))} of ${esc(r.blocks_in_range.toLocaleString('en'))} blocks were searched${r.rows_not_searched ? `; ${count(r.rows_not_searched, 'known transfer')} lie outside them` : ''}. The rest may hold more.` : 'All blocks of the range were searched.',
      r.unclear ? `${count(r.unclear, 'transfer')} could not be compared.` : '', r.left_out ? `${count(r.left_out, 'row')} of fake, zero-value or non-standard tokens not counted as missing.` : ''].filter(Boolean).join(' ') : '';
    return `${mark(RECEIVED, r.state, 'NOT_CHECKABLE')}<br>${r.detail ? esc(r.detail) + ' ' : ''}${facts}` + list(r.missing, r.missing_count, 'Missing from the trace') + list(r.extra, r.extra_count, 'Extra in the trace') +
      (r.native ? `<br>${mark(NATIVE, r.native.state, 'NOT_CHECKED')}<br>${esc(r.native.detail)}` : '');
  }
  function renderReceived(h, network) {
    if (!h) return '';
    if (!h.results.length) return `<h4>Received transfers</h4><p class="notice">${esc(h.message)}</p>`;
    const n = s => h.results.filter(r => r.state === s).length, rest = h.wallets_in_trace - h.wallets_checked;
    const parts = [[n('SAME'), 'the same'], [n('PARTIAL'), 'the same in the part that was read'], [n('MISSING'), 'with missing transfers'], [n('EXTRA'), 'with extra transfers'], [n('NOT_CHECKABLE'), 'not checkable']].filter(p => p[0]).map(p => `${esc(p[0])} ${p[1]}`).join(', ');
    return `<h4>Received transfers</h4><p>${count(h.wallets_checked, 'wallet')} checked against ${esc(h.second_source)}: ${parts}.${rest > 0 ? ` ${count(rest, 'more wallet')} not checked.` : ''}</p>` +
      h.results.map(r => `<div style="border-top:1px solid #8886;padding:10px 0;overflow-wrap:anywhere">${addrLink(network, r.address)}<br>${receivedCell(r, network)}</div>`).join('') +
      `<p class="hint">${esc(h.note)}</p>`;  // blocks, not a table: the text stays readable on a phone
  }

  function render(d) {
    if (d.status === 'NO_SECOND_SOURCE') return `<p class="notice">${esc(d.message)}</p>`;
    const s = d.summary, open = s.NOT_FOUND + s.UNAVAILABLE + s.NOT_CHECKABLE;
    const head = s.compared ? `${s.CONFIRMED} of ${s.compared} compared transfers are the same in ${d.second_source}.` : `Nothing could be compared with ${d.second_source}.`;
    const rest = s.transfers_in_trace - s.transfers_checked;
    const rows = d.results.filter(r => r.state !== 'CONFIRMED').sort((a, b) => (b.state === 'DIFFERENT') - (a.state === 'DIFFERENT')).slice(0, 50);
    return `<p><span class="badge ${s.DIFFERENT ? 'b-bad' : s.compared ? 'b-ok' : 'b-warn'}">${s.DIFFERENT ? 'Differences found' : s.compared ? 'Confirmed' : 'Not verified'}</span> ${esc(head)}</p>` +
      `<p class="hint">First source: ${esc(d.first_sources.join(', ') || 'not stated')}. ` + (open ? `${esc(open)} checked transfers have no answer. ` : '') +
      (rest > 0 ? `${esc(rest)} transfers were not checked: one check reads up to ${esc(s.transactions_checked)} transactions, paths and flagged wallets first. ` : '') + `Checked ${esc(fmtTime(d.checked_at))}.</p>` +
      (rows.length ? '<div class="tablewrap">' + table(['Transaction', 'From', 'To', 'Amount', 'Result'], rows.map(r => [txLink(d.network, r.tx_hash), addrLink(d.network, r.from), addrLink(d.network, r.to),
        esc(`${r.amount ?? '—'} ${r.asset || ''}`), `<b>${esc(STATES[r.state] || r.state)}</b><br>${esc(r.detail)}`])) + '</div>' : '') + `<p class="hint">${esc(d.note)}</p>` + renderHistories(d.histories, d.network) + renderReceived(d.received, d.network);
  }

  function reset(trace) {
    current = trace; run += 1; globalThis.traceVerify.result = null;
    document.getElementById('gVerify').classList.toggle('hidden', !(trace && (trace.edges || []).some(x => x.tx_hash)));
    document.getElementById('gVerifyOut').innerHTML = '';
  }

  function install() {
    const button = document.getElementById('gVerify'), out = document.getElementById('gVerifyOut');
    if (!button) return;
    button.addEventListener('click', async () => {
      if (!current) return;
      const mine = run;
      button.disabled = true; out.innerHTML = '<p class="hint">Reading the transfers again from a second source. This can take up to a minute.</p>';
      try {
        const d = await api('/api/v1/intel/trace/verify', {method: 'POST', body: JSON.stringify(request(current))});
        if (mine === run) {  // a new trace may have replaced this one meanwhile
          out.innerHTML = render(d); globalThis.traceVerify.result = d;
          if (globalThis.findingReview) globalThis.findingReview.refresh();
        }
      } catch (err) { if (mine === run) out.innerHTML = `<div class="message error">${esc(err.message)}</div>`; }
      finally { button.disabled = false; }
    });
  }
  globalThis.traceVerify = {request, render, reset, install, result: null};
  if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', install, {once: true});
})();
