// AMLPro S5.12: DAO governance card (proposals, voting concentration) beside the DeFi pool history on the Explorer utilities page.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const base = (net, address) => `/api/v1/intel/defi/${encodeURIComponent(net)}/governor/${encodeURIComponent(address)}`;
  const row = (label, html) => `<div style="overflow-wrap:anywhere"><span class="hint">${e(label)}:</span> ${html}</div>`;
  const who = (net, a) => a ? addrLink(net, a, a) : 'not given';
  const wait = s => s == null ? 'unknown' : s >= 86400 ? +(s / 86400).toFixed(1) + ' days' : s >= 3600 ? +(s / 3600).toFixed(1) + ' hours' : Math.round(s / 60) + ' minutes';
  const units = (d, value) => value == null ? 'not given' : `${e(value)} ${d.token_decimals == null ? '(smallest units)' : e(d.token_symbol || 'votes')}`;
  const pct = s => s == null ? 'not known' : e(s) + '%';
  const notes = list => (list || []).map(n => `<p class="hint">${e(n)}</p>`).join('');
  let seq = 0, shown = null;

  function labelsHtml(f) {
    if (!f) return '';
    const labels = (f.labels || []).map(l => `${l.label} (${l.classification}, ${l.source})`).join('; ');
    return labels ? ` <small class="hint">${e(labels)}</small>` : '';
  }

  function pointsHtml(items, unchecked) {
    return (items.length ? '<b>Points to check</b><ul>' + items.map(i => `<li>${e(i.text)}${(i.actions || []).length ? ' (call ' + e(i.actions.slice(0, 10).join(', ') + (i.actions.length > 10 ? ' and more' : '')) + ')' : ''}</li>`).join('') + '</ul>'
      : '<p class="hint">No points from AMLPro\'s short list. This does not mean that the proposal is safe.</p>') +
      ((unchecked || []).length ? `<p class="hint">Not checked: ${e(unchecked.join('; '))}.</p>` : '');
  }

  function windowHtml(p) {
    const blocks = p.voting_unit === 'Ethereum block' ? 'Ethereum blocks' : p.voting_unit === 'block' ? 'blocks' : '';
    return (p.starts_at && p.ends_at ? `${e(fmtTime(p.starts_at))} to ${e(fmtTime(p.ends_at))}` : `${blocks} ${e(p.start)} to ${e(p.end)}`) +
      (p.voting_seconds == null ? '' : `, about ${e(wait(p.voting_seconds))}`);
  }

  function actionHtml(net, a, i) {
    return `<li>${e(i + 1)}. <b>${e(a.function || (a.selector ? 'Unknown function ' + a.selector : a.calls ? 'Unknown call' : 'Payment without a function call'))}</b>` + row('On contract', who(net, a.target)) +
      (a.value_wei !== '0' ? row('Native coin sent (wei)', e(a.value_wei)) : '') +
      (a.arguments && a.arguments !== '0x' ? `<details><summary style="min-height:24px">Call data</summary><div class="mono">${e(a.arguments)}${a.arguments_cut ? '…' : ''}</div></details>` : '') + '</li>';
  }

  function proposalHtml(d, p, i) {
    return `<div class="message" style="overflow-wrap:anywhere"><b>Proposal</b> <span class="mono">${e(p.proposal_id)}</span> <span class="badge">${e(p.state_now === 'unknown' ? 'state unknown' : p.state_now)}</span>` +
      row('Made by', who(d.network, p.proposer) + labelsHtml(p.proposer_facts)) + row('Made at', `${p.timestamp ? e(fmtTime(p.timestamp)) : 'time unknown'}, block ${e(p.block)}`) + row('Voting', windowHtml(p)) +
      row('Transaction', `<button type="button" class="link mono" data-tx="${e(p.tx_hash)}" data-net="${e(d.network)}">${e(p.tx_hash)}</button>`) + pointsHtml(p.indicators, p.not_checked) +
      `<details><summary style="min-height:24px">Calls it would make (${e(p.actions_total)})</summary><ul style="list-style:none;padding:0">${p.actions.map((a, n) => actionHtml(d.network, a, n)).join('')}</ul>` +
      (p.actions_total > p.actions.length ? `<p class="hint">${e(p.actions_total - p.actions.length)} more calls are not shown.</p>` : '') + '</details>' +
      `<details><summary style="min-height:24px">Description written by the proposer (not verified)</summary><div style="white-space:pre-wrap">${e(p.description || 'empty')}</div>${p.description_cut ? '<p class="hint">Cut here. The full text is in the transaction.</p>' : ''}</details>` +
      `<button class="btn secondary mt" type="button" data-gov-votes="${i}">Who voted</button><div data-gov-out="${i}" role="status" aria-live="polite"></div></div>`;
  }

  function governorHtml(d) {
    const g = d.governor, net = d.network;
    const open = (label, a) => a ? row(label, `${who(net, a)} <button class="btn secondary" type="button" data-investigate="${e(a)}" data-net="${e(net)}">Open history and trace</button>`) : row(label, 'the contract gives none');
    return `<div class="message"><b>${e(g.name || 'Governor contract')}</b> <span class="badge ${g.confirmed ? '' : 'b-warn'}">${g.confirmed ? 'answers like a Governor' : 'unconfirmed'}</span>` +
      open('Timelock (often holds the treasury)', g.timelock) + (g.timelock ? `<button class="btn secondary" type="button" data-treasury="${e(g.timelock)}" data-net="${e(net)}">Treasury flows</button>` : '') + open('Voting token', g.token) +
      (g.not_read.length ? `<p class="hint">Could not be asked just now: ${e(g.not_read.join(', '))}.</p>` : '') +
      '<p class="hint">The name is chosen by the contract. A copy can use the name of a known project.</p></div>';
  }

  function proposalsHtml(d) {
    return governorHtml(d) + `<p><b>${e(d.found)} proposal${d.found === 1 ? '' : 's'}</b> found in blocks ${e(d.read.from_block)} to ${e(d.read.to_block)}.` +
      (d.found ? '' : ` This covers only these blocks${d.unread.length ? '; earlier blocks are unknown' : ''}.`) + '</p>' + d.proposals.map((p, i) => proposalHtml(d, p, i)).join('') + notes(d.notes) +
      (d.older_before != null && d.older_before > 0 ? `<button class="btn secondary" type="button" data-gov-older="${e(d.older_before)}">Read older blocks</button>` : '') +
      `<p class="hint">Source: ${e(d.source)} · ${e(fmtTime(d.retrieved_at))}</p>`;
  }

  function votesHtml(d) {
    const part = d.status === 'partial' || d.status === 'mismatch', t = d.top_share;
    let out = notes(d.notes.slice(0, -1));
    if (d.status === 'not_started') return out;
    out += row(part ? 'Voters read' : 'Voters', e(d.voters)) + row(part ? 'Votes read' : 'Votes', units(d, d.votes_read)) + row('Quorum the contract asks for', units(d, d.quorum));
    out += '<ul>' + d.choices.map(c => `<li>${e(c.choice)}: ${units(d, c.votes)} from ${e(c.voters)} voter${c.voters === 1 ? '' : 's'}${c.share == null ? '' : ', ' + pct(c.share)}</li>`).join('') + '</ul>';
    if (d.contract_count) out += row("The contract's own count", Object.entries(d.contract_count).map(([k, v]) => `${e(k)} ${e(v)}`).join(' · '));
    out += t ? row('Share of the votes cast', `largest voter ${pct(t[1])} · largest 5 ${pct(t[5])} · largest 10 ${pct(t[10])}`) : row('Share of the largest voters', part ? 'not known, because the votes were not all read' : 'none, no votes were cast');
    if (d.indicators.length) out += pointsHtml(d.indicators);
    if (d.top_voters.length) out += `<details><summary style="min-height:24px">Largest voters${part ? ' among those read' : ''}</summary><ol>` + d.top_voters.map(v => `<li>${who(d.network, v.address)}${labelsHtml(v.facts)}<br>${units(d, v.votes)}${v.share == null ? '' : ', ' + pct(v.share)}</li>`).join('') + '</ol></details>';
    return out + notes(d.notes.slice(-1));
  }

  async function read(before) {
    const net = $('govNet').value, address = $('govAddress').value.trim(), out = $('govOut'), run = ++seq;
    if (!/^0x[0-9a-fA-F]{40}$/.test(address)) { out.innerHTML = '<div class="message error">Enter a contract address: 0x followed by 40 hexadecimal characters.</div>'; return; }
    $('govBtn').disabled = true;
    out.innerHTML = '<div class="message">Reading proposals. This can take up to a minute…</div>';
    try {
      const d = await api(base(net, address) + (before == null ? '' : '?before=' + encodeURIComponent(before)));
      if (run !== seq) return;
      shown = d; out.innerHTML = proposalsHtml(d);
    } catch (err) { if (run === seq) out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { if (run === seq) $('govBtn').disabled = false; }
  }

  async function readVotes(button) {
    const d = shown, p = d?.proposals[Number(button.dataset.govVotes)], out = document.querySelector(`[data-gov-out="${button.dataset.govVotes}"]`);
    if (!p || !out) return;
    button.disabled = true; out.innerHTML = '<p class="hint">Reading votes. This can take up to a minute…</p>';
    try { out.innerHTML = votesHtml(await api(`${base(d.network, d.address)}/proposal/${encodeURIComponent(p.proposal_id)}/votes?block=${encodeURIComponent(p.block)}`)); }
    catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { button.disabled = false; }
  }

  // S5.12.04: every operation of one timelock still waiting, from its events and checked with the contract.
  function pendingHtml(d) {
    const items = d.items || [];
    return `<div class="message"><b>${e(d.waiting_count)} waiting operation${d.waiting_count === 1 ? '' : 's'}</b> of ${e(d.operations_seen)} seen` +
      ` · ${d.complete ? 'full event history read' : '<b>INCOMPLETE</b>'}</div>` + notes(d.notes) +
      items.map(i => `<div class="message" style="overflow-wrap:anywhere"><b>Operation</b> <span class="mono">${e(i.operation)}</span> <span class="badge">${e(i.state_now)}</span>` +
        row('Timelock', e(i.style)) + row('Can run from', i.ready_at ? e(fmtTime(i.ready_at)) : (i.calls[0] && i.calls[0].earliest_at ? e(fmtTime(i.calls[0].earliest_at)) : 'not known')) +
        row('Minimum wait', e(wait(i.minimum_delay_seconds))) + row('Planned in', i.planned_tx ? txLink(d.network, i.planned_tx) : 'not known') +
        `<ol style="margin:4px 0 0;padding-left:0;list-style:none">${(i.calls || []).map((c, n) => actionHtml(d.network, c, n)).join('')}</ol>` +
        (i.calls_omitted ? `<p class="hint">${e(i.calls_omitted)} more calls are not shown.</p>` : '') + '</div>').join('') +
      `<p class="hint">${e(d.note)}</p>`;
  }

  async function readPending() {
    const net = $('govNet').value, address = $('tlAddress').value.trim(), out = $('tlOut');
    if (!/^0x[0-9a-fA-F]{40}$/.test(address)) { out.innerHTML = '<div class="message error">Enter a timelock contract address: 0x followed by 40 hexadecimal characters.</div>'; return; }
    $('tlBtn').disabled = true; out.innerHTML = '<div class="message">Reading the timelock. This can take up to a minute…</div>';
    try { out.innerHTML = pendingHtml(await api(`/api/v1/intel/defi/${encodeURIComponent(net)}/timelock/${encodeURIComponent(address)}/pending`)); }
    catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { $('tlBtn').disabled = false; }
  }

  function fillNetworks() {
    if (!$('govNet') || typeof NETS === 'undefined') return;
    $('govNet').innerHTML = NETS.filter(n => n.family === 'EVM').map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join('');
  }

  document.addEventListener('DOMContentLoaded', () => {
    const page = document.querySelector('.page[data-page="utilities"]');
    if (!page || document.getElementById('govCard')) return;
    page.insertAdjacentHTML('beforeend', '<div class="card mt" id="govCard"><div class="sectionhead"><div><h2>DAO governance</h2><small>Proposals of one Governor contract, what they would do, and how concentrated the votes are</small></div><span class="badge">READ ONLY</span></div>' +
      '<form id="govForm" class="formrow"><select class="field" id="govNet" aria-label="Network"></select><input class="field" id="govAddress" aria-label="Governor contract address" placeholder="Governor contract address (0x…)" style="flex:1 1 300px;min-width:0" maxlength="42" required>' +
      '<button class="btn" type="submit" id="govBtn">Read proposals</button></form><p class="hint">To get an alert for each new proposal, add the contract to your watchlist and turn on governance alerts in its rules.</p><div id="govOut" class="mt" role="status" aria-live="polite"></div>' +
      '<form id="tlForm" class="formrow mt"><input class="field" id="tlAddress" aria-label="Timelock contract address" placeholder="Timelock contract address (0x…), same network" style="flex:1 1 300px;min-width:0" maxlength="42" required>' +
      '<button class="btn secondary" type="submit" id="tlBtn">Read waiting operations</button></form><div id="tlOut" class="mt" role="status" aria-live="polite"></div></div>');
    fillNetworks();
    window.addEventListener('amlpro:networks-ready', fillNetworks);
    $('govForm').addEventListener('submit', event => { event.preventDefault(); read(); });
    $('tlForm').addEventListener('submit', event => { event.preventDefault(); readPending(); });
    $('govOut').addEventListener('click', event => {
      const older = event.target.closest('[data-gov-older]'), voters = event.target.closest('[data-gov-votes]');
      if (older) read(older.dataset.govOlder); else if (voters) readVotes(voters);
    });
  });
  globalThis.governanceUi = {proposalsHtml, votesHtml, pendingHtml};
})();
