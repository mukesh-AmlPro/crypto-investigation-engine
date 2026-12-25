// AMLPro: read-only Safe multisig monitor page (issue #142). Never signs or submits anything.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const SEV = {critical: 'b-bad', high: 'b-warn', medium: 'b-warn', low: '', info: ''};
  const STATE = {proposed: 'Proposed', awaiting_execution: 'Ready to execute', executed_success: 'Executed',
                 executed_failed: 'Executed – failed', replaced: 'Replaced (nonce used)',
                 execution_outcome_unknown: 'Executed – outcome unknown', status_unknown: 'Status unknown'};

  function findingsHtml(list) {
    if (!list || !list.length) return '<span class="hint">No review points</span>';
    return list.map(f => `<div><span class="badge ${SEV[f.severity] || ''}">${e(f.severity)}</span> ${e(f.code.replace(/_/g, ' '))}` +
      `<br><span class="hint">${e(f.explanation)}</span></div>`).join('');
  }

  // Who has signed, in time order, and how many signatures are still missing. A signature of a former owner does not count.
  function approvalsHtml(t, c) {
    const owners = (c.owners || []).map(o => String(o).toLowerCase()), pending = ['proposed', 'awaiting_execution'].includes(t.state);
    const need = pending ? c.threshold ?? t.confirmations_required : t.confirmations_required, seen = new Set();
    const signed = t.confirmations.slice().sort((a, b) => String(a.submitted_at || '').localeCompare(String(b.submitted_at || ''))).map(x => { const key = String(x.owner).toLowerCase(), counts = !seen.has(key) && (!pending || !owners.length || owners.includes(key)); seen.add(key); return {...x, counts}; });
    const valid = signed.filter(x => x.counts).length, open = need == null ? null : Math.max(0, need - valid), waiting = pending && open ? owners.filter(o => !seen.has(o)) : [];
    const dots = need == null ? '' : `<span class="ds-steps" aria-hidden="true">${Array.from({length: Math.min(need, 12)}, (_, i) => `<i${i < valid ? ' class="on"' : ''}></i>`).join('')}</span>`;
    return `<b>${e(valid)} of ${e(need ?? 'unknown')}</b> ${dots}<details><summary class="hint">Who signed</summary><div class="ds-timeline mt">${signed.map(x => `<div><time>${x.submitted_at ? e(fmtTime(x.submitted_at)) : 'time not given'}</time><br><span class="mono" title="${e(x.owner)}">${e(short(x.owner))}</span>${x.counts ? '' : ' <span class="hint">does not count</span>'}</div>`).join('')}` +
      (pending && open ? `<div class="pending"><b>${e(open)} more needed</b>${waiting.length ? `<br><span class="hint">not signed yet: ${waiting.map(o => e(short(o))).join(', ')}</span>` : ''}</div>` : '') + (signed.length || (pending && open) ? '' : '<div class="pending">No signature is recorded.</div>') + '</div></details>';
  }
  globalThis.safeApprovalsHtml = approvalsHtml;

  function callHtml(c, depth = 0) {
    const head = `${e(c.operation)} → ${c.to ? `<span class="mono" title="${e(c.to)}">${e(short(c.to))}</span>` : '—'} · ` +
      `<strong>${e(c.method || c.kind.replace(/_/g, ' '))}</strong>` + (c.value_wei !== '0' ? ` · value ${e(c.value_wei)} wei` : '');
    const args = Object.entries(c.args || {}).map(([k, v]) => `<span class="hint">${e(k)}=</span><span class="mono">${e(short(v))}</span>`).join(' ');
    const sub = (c.calls || []).map(x => callHtml(x, depth + 1)).join('');
    return `<div style="margin-left:${depth * 14}px">${head}${args ? '<br>' + args : ''}${c.error ? `<br><span class="hint">${e(c.error)}</span>` : ''}${sub}</div>`;
  }

  async function inspect(ev) {
    ev.preventDefault();
    const net = $('sfNet').value, addr = $('sfAddr').value.trim(), out = $('sfOut');
    $('sfHistOut').innerHTML = '';
    out.innerHTML = '<div class="message">Reading the Safe Transaction Service…</div>';
    try {
      const d = await api(`/api/v1/intel/safe/${net}/${encodeURIComponent(addr)}`);
      const c = d.config;
      const rows = d.transactions.map(t => [e(t.nonce ?? '—'), `<span class="tag">${e(STATE[t.state] || t.state)}</span>`,
        callHtml(t.decoded), approvalsHtml(t, c) +
          (t.threshold_note ? `<br><small class="hint">${e(t.threshold_note)}</small>` : ''),
        findingsHtml(t.findings), t.execution_tx_hash ? txLink(net, t.execution_tx_hash) : '—']);
      out.innerHTML = `<div class="kv"><div><span class="hint">Threshold</span><br><strong>${e(c.threshold)} of ${e(c.owners.length)}</strong></div>` +
        `<div><span class="hint">Nonce</span><br><strong>${e(c.nonce)}</strong></div><div><span class="hint">Version</span><br><strong>${e(c.version || '—')}</strong></div>` +
        `<div><span class="hint">Pending in this page</span><br><strong>${e(d.pending_count)}</strong></div></div>` +
        (d.unknown_count ? `<p class="hint">${e(d.unknown_count)} transaction(s) have an unknown status or outcome.</p>` : '') +
        `<p class="hint">Owners: ${c.owners.map(o => addrLink(net, o)).join(', ')}</p>` +
        (d.config_findings.length ? `<div class="mt">${findingsHtml(d.config_findings)}</div>` : '') +
        `<div class="tablewrap mt">${table(['Nonce', 'State', 'Call (decoded by AMLPro)', 'Confirmations', 'Review points', 'Execution tx'], rows)}</div>` +
        `<p class="hint">${e(d.screening_note || '')} Source: ${e(d.source)} · retrieved ${e(fmtTime(d.retrieved_at))} · ${e(d.methodology)}</p>` +
        `<p class="hint">${e(d.coverage)}</p>`;
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  const EVENT = {setup: 'Setup', owner_added: 'Owner added', owner_removed: 'Owner removed', threshold_changed: 'Threshold changed'};
  const STATE_TEXT = {complete: 'Complete', incomplete: 'Incomplete', unavailable: 'Unknown'};

  function signersHtml(d) {
    const net = d.network, links = list => list.map(o => addrLink(net, o)).join(', ');
    const what = x => `<strong>${e(EVENT[x.event] || x.event)}</strong> ` + (x.event === 'setup' ? `${e(x.threshold)} of ${e(x.owners.length)}: ${links(x.owners)}`
      : x.event === 'threshold_changed' ? 'to ' + e(x.threshold) : addrLink(net, x.owner));
    const gaps = d.unread.map(u => `<div class="message"><strong>Unknown</strong>: blocks ${e(u.from_block)} to ${e(u.to_block)} were not read.</div>`).join('');
    const rows = d.changes.slice().reverse().map(c => [e(c.timestamp ? fmtTime(c.timestamp) : 'Not read'), e(c.block), c.events.map(what).join('<br>'),
      c.owners_after ? `${e(c.threshold_after ?? 'unknown')} of ${e(c.owners_after.length)}` : 'Unknown', txLink(net, c.tx_hash)]);
    return `<h3>Signer history</h3><p><span class="tag">${e(STATE_TEXT[d.state] || d.state)}</span> ` +
      (d.read ? `Blocks ${e(d.read.from_block)} to ${e(d.read.to_block)} were read.` : 'No blocks were read.') + '</p>' + gaps +
      (d.current.owners ? `<p class="hint">Now: ${e(d.current.threshold ?? 'unknown')} of ${e(d.current.owners.length)} · ${links(d.current.owners)}</p>` : '') +
      (rows.length ? `<div class="tablewrap mt">${table(['Time', 'Block', 'Change', 'Threshold and owners after', 'Transaction'], rows)}</div>`
        : `<p>${d.read ? 'No signer change in the blocks that were read.' : 'The signer history is unknown.'}</p>`) +
      (d.changes_omitted ? `<p class="hint">${e(d.changes_omitted)} older changes are not listed.</p>` : '') +
      d.notes.map(n => `<p class="hint">${e(n)}</p>`).join('') + `<p class="hint">Source: ${e(d.source)} · retrieved ${e(fmtTime(d.retrieved_at))}</p>`;
  }

  async function signers() {
    const net = $('sfNet').value, addr = $('sfAddr').value.trim(), out = $('sfHistOut'), button = $('sfHistory');
    if (!$('sfForm').reportValidity()) return;
    button.disabled = true; out.innerHTML = '<div class="message">Reading the owner and threshold events…</div>';
    try { out.innerHTML = signersHtml(await api(`/api/v1/intel/safe/${encodeURIComponent(net)}/${encodeURIComponent(addr)}/signers`)); }
    catch (err) { out.innerHTML = `<div class="message error">${e(err.message)} The signer history is unknown.</div>`; }
    finally { button.disabled = false; }
  }

  async function decode(ev) {
    ev.preventDefault();
    const out = $('sfDecodeOut');
    try {
      const d = await api(`/api/v1/intel/safe/${$('sfNet').value}/decode`, {method: 'POST', body: JSON.stringify({
        safe: $('sfAddr').value.trim(), to: $('sfdTo').value.trim(), value: $('sfdValue').value.trim() || '0',
        data: $('sfdData').value.trim() || '0x', operation: Number($('sfdOp').value)})});
      out.innerHTML = `<div class="message">${callHtml(d.decoded)}</div><div class="mt">${findingsHtml(d.findings)}</div>` +
        `<p class="hint">${e(d.screening_note || '')} ${e(d.statement)}</p>`;
    } catch (err) { out.innerHTML = `<div class="message error">${e(err.message)} (enter the Safe address above first)</div>`; }
  }

  async function loadWatches() {
    try {
      const d = await api('/api/v1/intel/safe/watches');
      $('sfCoverage').textContent = d.coverage;
      $('sfWatches').innerHTML = d.items.length ? table(['Network', 'Safe', 'Threshold', 'Last checked', 'Last error', ''], d.items.map(w => [
        e(w.network), addrLink(w.network, w.address), w.config ? e(`${w.config.threshold} of ${w.config.owners.length}`) : '—',
        e(fmtTime(w.last_checked_at)), e(w.last_error || '—'),
        `<button class="btn secondary" type="button" data-sf-check="${e(w.id)}">Check now</button> ` +
        `<button class="btn secondary" type="button" data-sf-remove="${e(w.id)}">Stop</button>`])) : '<div class="empty">No Safes monitored yet</div>';
    } catch (err) { $('sfWatches').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function watch() {
    try {
      await api('/api/v1/intel/safe/watches', {method: 'POST', body: JSON.stringify({network: $('sfNet').value, address: $('sfAddr').value.trim()})});
      notify('Safe added to monitoring. The first check records a baseline.'); loadWatches();
    } catch (err) { notify(err.message, 'error'); }
  }

  async function onClick(ev) {
    const check = ev.target.closest('[data-sf-check]'), remove = ev.target.closest('[data-sf-remove]');
    try {
      if (check) {
        const r = await api(`/api/v1/intel/safe/watches/${check.dataset.sfCheck}/check`, {method: 'POST'});
        const unknown = r.unknown ? ` · ${r.unknown} with unknown status or outcome` : '';
        notify(r.status === 'ok' ? `${r.baseline ? 'Baseline recorded' : 'Checked'} · ${r.alerts} new alert(s)${unknown}` : r.error, r.status === 'ok' ? '' : 'error');
        loadWatches();
      } else if (remove) {
        await api(`/api/v1/intel/safe/watches/${remove.dataset.sfRemove}`, {method: 'DELETE'}); loadWatches();
      }
    } catch (err) { notify(err.message, 'error'); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('sfForm').addEventListener('submit', inspect);
    $('sfDecodeForm').addEventListener('submit', decode);
    $('sfWatch').addEventListener('click', watch);
    $('sfHistory').addEventListener('click', signers);
    $('sfRefresh').addEventListener('click', loadWatches);
    $('sfWatches').addEventListener('click', onClick);
    const open = () => {
      if (location.hash !== '#safe') return;
      loadWatches();
      if (!$('sfNet').options.length) api('/api/v1/intel/safe/networks').then(d => {
        $('sfNet').innerHTML = d.networks.map(n => `<option value="${e(n.id)}">${e(n.id)}</option>`).join('');
      }).catch(err => notify(err.message, 'error'));
    };
    window.addEventListener('hashchange', open);
    open();
  });
})();
