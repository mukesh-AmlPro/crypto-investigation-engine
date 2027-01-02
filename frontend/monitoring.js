// AMLPro: monitoring rules, alerts and notification preferences (Watchlist page).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let rulesFor = null, alertCursor = null, alertCursorStack = [], alertHasMore = false, assignees = null;
  let groupAlerts = false, currentAlertItems = [];
  let serverGroupsOpen = false;
  let serverGroupsState = {status: 'idle', items: [], hasMore: false, nextOffset: null, offset: 0, groupCount: 0};
  // Plain-language reason for "flagged funds arrived" alerts (S6.6), shown above the raw details.
  function flaggedSummary(a) {
    const d = a.details || {};
    const why = list => (list || []).map(x => `${e(x.source)}: ${e(x.reason)}` + (x.case_id ? ` (case ${e(x.case_id)})` : '')).join('; ');
    if (a.alert_type === 'flagged_inflow') return `<div class="hint">Sender is flagged — ${why(d.flagged)}</div>`;
    if (a.alert_type === 'flagged_outflow') return `<div class="hint">Recipient is flagged — ${why(d.flagged)}</div>`;
    if (a.alert_type === 'flagged_inflow_indirect' && d.exposure) {
      const x = d.exposure;
      return `<div class="hint">Path: ${addrLink(a.network, x.flagged_source)} → ${addrLink(a.network, d.counterparty)} → watched address. ` +
        `Flagged because ${why(x.reasons)}.</div><div class="hint">${e(x.note)}</div>`;
    }
    return '';
  }
  const sevClass = s => s === 'critical' || s === 'high' ? 'b-bad' : s === 'medium' ? 'b-warn' : 'b-ok';

  let statusRequest = 0;
  async function loadStatus(pages = []) {
    const request = ++statusRequest;
    try {
      const query = pages.length ? '?after_watch=' + encodeURIComponent(pages[pages.length - 1]) : '';
      const s = await api('/api/v1/monitoring/status' + query);
      if (request !== statusRequest) return;
      $('monStatus').textContent = (s.background_job ? `Automatic checks every ${s.interval_minutes} min` : 'Automatic checks are off') +
        (s.last_run_at ? ` · last run ${fmtTime(s.last_run_at)}` : '');
      $('monCoverage').textContent = s.coverage;
      const impact = globalThis.monitoringHealthUi?.outageSummary?.(s.outage_summary, pages.length + 1);
      if (impact) {
        const panel = $('monCoverage');
        panel.insertAdjacentHTML('beforeend', impact);
        panel.querySelector('[data-impact-next]')?.addEventListener('click', () => loadStatus([...pages, s.outage_summary.next_watch]));
        panel.querySelector('[data-impact-back]')?.addEventListener('click', () => loadStatus(pages.slice(0, -1)));
      }
    } catch (err) {
      if (request !== statusRequest) return;
      $('monCoverage').textContent = '';
      $('monStatus').textContent = err.message;
      if (pages.length) {
        const retry = document.createElement('button');
        retry.type = 'button';
        retry.textContent = 'Reload newest watches';
        retry.addEventListener('click', () => loadStatus());
        $('monCoverage').append(retry);
      }
    }
  }

  // Asked again when the block could no longer be replaced (S6.13.01). The alert stays as it was raised.
  function chainCheckHtml(c) {
    if (!c) return '';
    const text = {GONE: 'This transaction is no longer on the chain. The network replaced its block, so the transfer did not take place.', WAITING: 'This transaction is in no block any more and waits again. The transfer has not taken place yet.',
      MOVED: `The network replaced the block. This transaction is now in block ${e(c.block)}.`, SAME: 'Checked again later: the transaction is still in the same block.'}[c.state];
    return text ? `<p class="${c.state === 'SAME' ? 'hint' : ''}">${c.state === 'SAME' ? '' : '<span class="badge b-bad">Changed</span> '}${text} <span class="hint">${e(fmtTime(c.checked_at))}</span></p>` : '';
  }
  function confirmationSummary(details) {
    const observation = details && typeof details === 'object' ? details.confirmation : null;
    if (!observation || typeof observation !== 'object') return '';
    const labels = {
      observed: 'Observed confirmation depth',
      pending: 'Provider reports unconfirmed',
      unknown: 'Unknown',
      height_mismatch: 'Height mismatch',
      not_available: 'Not available for this network',
      not_checked: 'Not checked'
    };
    const status = labels[observation.status] || 'Unknown';
    const confirmations = Number.isSafeInteger(observation.confirmations) && observation.confirmations >= 0
      ? ' · ' + observation.confirmations + ' confirmations' : '';
    const inclusion = Number.isSafeInteger(observation.inclusion_block) && observation.inclusion_block >= 0
      ? ' · inclusion block ' + observation.inclusion_block : '';
    const latest = Number.isSafeInteger(observation.latest_block) && observation.latest_block >= 0
      ? ' · observed head ' + observation.latest_block : '';
    const note = typeof observation.note === 'string' ? observation.note : '';
    return '<div class="hint" data-confirmation-observation><strong>Confirmation evidence:</strong> ' +
      e(status + confirmations + inclusion + latest) + (note ? '<br>' + e(note) : '') +
      '<br><span>Observed depth does not establish protocol finality.</span></div>';
  }

  function behaviourExplanation(a) {
    const d = a.details || {};
    const n = value => Number.isFinite(value) && value >= 0 ? value : 'unknown';
    let basis;
    switch (a.alert_type) {
      case 'dormant_reactivated':
        basis = `Observed activity gap: ${n(d.idle_days)} days. Rule minimum: ${n(d.minimum_idle_days)} days. Previous activity: ${d.previous_activity || 'unknown'}. Check for gaps in provider history.`;
        break;
      case 'velocity_spike':
        basis = `${n(d.transfers)} transfers on ${d.day || 'an unknown date'} against a threshold of ${n(d.limit)}. The rule uses the higher of 20 or five times the average (${n(d.average_active_day)}) over ${n(d.baseline_days)} active days in the previous 30 days.`;
        break;
      case 'possible_structuring': {
        const direction = d.direction === 'in' ? 'incoming' : d.direction === 'out' ? 'outgoing' : 'unknown';
        const refs = Array.isArray(d.transfers) ? d.transfers.filter(hash => typeof hash === 'string' && hash.trim()).length : 0;
        basis = `The rule looks for at least three transfers in one direction during one check, each at or above 80% and below 100% of the threshold. Threshold: ${d.threshold || 'unknown'}. Direction: ${direction}. Recorded count: ${n(d.transfer_count)}. ` +
          (d.asset ? `Asset: ${d.asset}${d.contract ? ' · Contract: ' + d.contract : ''}.` : 'Asset grouping was not recorded. Transfers may span different assets.') +
          (refs ? ` Transfer references in Details: ${refs}.` : ' No transfer references were recorded.') +
          (d.transfer_count > 20 ? ' The rule saves at most the first 20 transfer references.' : '');
        break;
      }
      case 'rapid_pass_through':
        basis = `Received ${d.first_amount || 'unknown'} ${d.asset || ''} and sent ${d.matched_amount || 'unknown'} (${n(d.share_pct)}%) within ${n(d.minutes)} minutes. The rule looks for 90% to 110% in the same asset within ${n(d.window_minutes)} minutes. Payment processors and shared services can look the same.`;
        break;
      case 'circular_flow':
        if (Array.isArray(d.through) && d.through.length === 2) {
          basis = `Sent ${d.first_amount || 'unknown'} ${d.asset || ''} to ${d.through[0]}, which sent ${d.middle_amount || 'unknown'} to ${d.through[1]} (${d.middle_tx || 'transaction unknown'}). That address sent ${d.matched_amount || 'unknown'} (${n(d.share_pct)}%) back after ${n(d.minutes)} minutes. The rule compares amounts, asset and times within 24 hours; it does not show that the same money came back. A service without a label can look the same, and longer loops need a trace.`;
          break;
        }
        basis = `Sent ${d.first_amount || 'unknown'} ${d.asset || ''} to ${d.counterparty || 'unknown'} and received ${d.matched_amount || 'unknown'} (${n(d.share_pct)}%) back after ${n(d.minutes)} minutes. The rule covers direct returns within 24 hours. Refunds and loans can look the same, and longer loops need a trace.`;
        break;
      case 'custom_rule':
        basis = (Array.isArray(d.rules) ? d.rules.map(r => `${r.name}: ${(r.matched || []).join(' and ')}`).join('. ') : 'Rule details were not recorded') + '. You wrote this rule for the wallet; it is not an AMLPro finding.';
        break;
      case 'delegation_changed':
      case 'delegation_risky':
        basis = `Delegation before: ${d.previous_delegate || 'none'}. Now: ${d.delegate || 'none'}. ` + (Array.isArray(d.warning) && d.warning.length ? d.warning.join('. ') + '. ' : '') + 'A delegated wallet runs the contract\'s code. Changes undone between two checks are not seen.';
        break;
      case 'contract_control_changed': {
        const count = list => Array.isArray(list) ? list.length : 0;
        basis = `${d.change || 'A contract control changed'}${d.to ? ': ' + (d.from ? d.from + ' -> ' : '') + d.to : ''}${d.account ? ': account ' + d.account : ''}. ` +
          `Within 24 hours: ${count(d.nearby_changes)} other control changes and ` +
          (d.large_outgoing_known === false ? 'large outgoing transfers unknown, because no large-transfer limit is set on this watch'
            : d.large_outgoing_known === null ? 'large outgoing transfers unknown, because the large-transfer limit could not be read'
            : `${count(d.nearby_large_outgoing)} large outgoing transfers already in your alerts`) +
          ` (see Details). This is timing, not proof of cause. Log coverage: ${d.log_coverage || 'unknown'}`;
        break;
      }
      case 'governance_proposal':
      case 'governance_proposal_flagged': {
        const points = Array.isArray(d.points_to_check) ? d.points_to_check : [], open = Array.isArray(d.not_checked) ? d.not_checked : [];
        basis = `A new proposal was made in this contract by ${d.proposer || 'an unknown address'}, with ${n(d.calls_total)} calls. ` + (d.confirmed ? '' : 'Unconfirmed: the contract does not answer like a Governor, or could not be asked. ') +
          (points.length ? 'Points to check: ' + points.join('; ') + '. These are facts about the calls, the voting time and the proposer, not a verdict. ' : 'No points from AMLPro\'s short list; this does not mean that the proposal is safe. ') +
          (open.length ? 'Not checked: ' + open.join('; ') + '. ' : '') + `Block coverage: ${d.log_coverage || 'unknown'}`;
        break;
      }
      case 'contract_mint_spike':
        basis = `${n(d.mints)} NFT mints${d.standard ? ' (' + d.standard + ')' : ''} were made in blocks ${n(d.from_block)} to ${n(d.to_block)}. The fixed limit is ${n(d.limit)} per check. A planned sale also does this.`;
        break;
      case 'bridge_large_transfer':
      case 'entity_large_transfer':
        basis = `${d.amount || 'An unknown amount of'} ${d.asset || 'an unnamed token'} went ${d.direction === 'out' ? 'to' : 'in from'} ${d.counterparty || 'an unknown address'}. The largest of the ${n(d.compared_with)} transfers before it in this direction was ${d.largest_before || 'unknown'}, the middle one ${d.middle_before || 'unknown'}. ${d.rule || ''} ${d.note || ''}`;
        break;
      case 'bridge_holdings_fell':
      case 'entity_holdings_fell':
        basis = `${d.asset || 'A token'} held: ${d.before || 'unknown'} at block ${n(d.from_block)}, ${d.now || 'unknown'} at block ${n(d.to_block)} (${d.fell_percent || 'unknown'}% less), over ${n(d.addresses_compared)} address(es) that were read both times. ${d.rule || ''} ${d.note || ''}`;
        break;
      case 'entity_addresses_changed':
        basis = `${n(d.added_total)} address(es) were added and ${n(d.removed_total)} taken away; ${n(d.addresses_now)} are labelled now. Added: ${(d.added || []).join(', ') || 'none'}. Removed: ${(d.removed || []).join(', ') || 'none'}. ${d.note || ''}`;
        break;
      case 'exchange_deposit':
      case 'bridge_deposit':
        basis = `Sent ${d.amount || 'unknown'} ${d.asset || ''} to an address labelled ${d.service || 'unknown'}. ` + (a.alert_type === 'bridge_deposit'
          ? 'Look for the matching arrival on the destination chain.' : 'The exchange can match this deposit to an account if asked through a legal channel.') + ' Labels can be out of date; check the source in Details.';
        break;
      case 'coordinated_wallets':
        basis = `${n(d.wallet_count)} wallets you watch ${d.direction === 'out' ? 'sent to' : 'received from'} ${d.counterparty || 'an unknown address'} between ${d.first_at || 'unknown'} and ${d.last_at || 'unknown'}: ${Array.isArray(d.wallets) ? d.wallets.join(', ') : 'unknown'}. ` +
          'The address may be a popular service that AMLPro has no label for. Identify it before treating the wallets as connected.';
        break;
      case 'correlated_alerts':
        basis = 'At least three distinct medium-or-higher alert types within one hour. Recorded types: ' +
          (Array.isArray(d.alert_types) && d.alert_types.length ? d.alert_types.join(', ') : 'unknown') + '. Check whether the same event explains several alerts.';
        break;
      default: return '';
    }
    return '<details><summary>Why this alert fired</summary><p>' + e(basis) +
      '</p><p class="hint">Alert ' + e(a.id) + ' · Review the evidence before drawing conclusions. This pattern does not establish intent.</p></details>';
  }

  function alertTransaction(a) {
    if (['velocity_spike', 'possible_structuring', 'coordinated_wallets', 'correlated_alerts'].includes(a.alert_type)) return '—';
    if (String(a.tx_hash || '').startsWith('pending-nonce:')) return '—';
    if (/^control:(?!0x)/.test(a.tx_hash || '')) return '—';
    const hash = String(a.tx_hash || '').replace(/^pending:/, '').replace(/^control:(0x[0-9a-f]{64}):\d+$/, '$1');
    return hash && hash !== 'self' ? txLink(a.network, hash) : '—';
  }

  function escalationBadge(a) {
    const x = a.escalation || {};
    return (x.overdue ? `<br><span class="badge b-bad">Overdue since ${e(fmtTime(x.due_at))}</span>` : '') +
      (x.escalated_at ? `<br><span class="badge b-warn" title="${e(x.reason)}">Escalated${x.kind === 'manual' ? ' by ' + e(x.by) : ''}</span>` : '');
  }

  // What has happened to one alert, in time order, and what is still open.
  function lifecycle(a) {
    const x = a.escalation || {}, done = a.status === 'resolved';
    const at = [[a.created_at, 'Raised', '']];
    if (x.escalated_at) at.push([x.escalated_at, 'Escalated', x.kind === 'manual' ? 'by ' + (x.by || 'a colleague') : 'the deadline had passed']);
    if (a.status !== 'open' && a.updated_at) at.push([done && a.resolved_at ? a.resolved_at : a.updated_at, done ? 'Resolved' : 'Acknowledged, in review', '']);
    at.sort((p, q) => String(p[0]).localeCompare(String(q[0])));
    const open = done ? '' : `<div class="pending"><b>${a.status === 'open' ? 'Waiting for somebody to acknowledge it' : 'Waiting for a result'}</b>${x.due_at ? `<br><span class="hint">due ${e(fmtTime(x.due_at))}${x.overdue ? ', overdue' : ''}</span>` : ''}</div>`;
    return `<div class="ds-timeline mt">${at.map(([t, what, more]) => `<div><time>${e(fmtTime(t))}</time><br><b>${e(what)}</b>${more ? ` <span class="hint">${e(more)}</span>` : ''}</div>`).join('')}${open}</div>`;
  }

  function alertRow(a) {
    return [
      e(fmtTime(a.created_at)), `<span class="badge ${sevClass(a.severity)}">${e(a.severity)}</span>`,
      `${e(a.title)}${flaggedSummary(a)}${behaviourExplanation(a)}${a.details?.check_limit ? `<p class="hint"><strong>Incomplete check:</strong> ${e(a.details.check_limit)}</p>` : ''}${chainCheckHtml(a.details?.chain_check)}${confirmationSummary(a.details)}<details><summary class="hint">History and details</summary>${lifecycle(a)}${a.why_this_severity ? `<p class="hint"><b>Why ${e(a.severity)}:</b> ${e(a.why_this_severity)}${a.rule_version ? ` Rules version ${e(a.rule_version)}.` : ''}</p>` : ''}${(a.outcomes || []).map(o => `<p class="hint"><b>${e(OUTCOMES[o.outcome] || o.outcome)}.</b> ${e(o.reason)} (${e(o.set_by)}, ${e(fmtTime(o.set_at))})</p>`).join('')}<pre class="message" style="max-height:200px;overflow:auto">${e(JSON.stringify(a.details, null, 2))}</pre></details>` +
        `<div class="al-comments hidden" data-alc="${e(a.id)}"></div>`,
      addrLink(a.network, a.address), alertTransaction(a),
      e(a.status) + escalationBadge(a) + (a.case_id ? `<br><span class="hint">case ${e(a.case_id)}</span>` : ''),
      assigneeSelect(a),
      `<div class="formrow">` +
        `<label><input type="checkbox" data-bulk-id="${e(a.id)}" aria-label="Select ${e(a.title)}"> Select</label>` +
        (a.status === 'open' ? `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="acknowledged">Acknowledge</button>` : '') +
        (a.status !== 'resolved' ? `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="resolved">Resolve</button>` :
          `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="open">Reopen</button>`) +
        '<details class="ds-more"><summary>More</summary><div class="formrow">' +
        `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="comments">Comments (${Number(a.comment_count || 0)})</button>` +
        `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="deliveries">Delivery</button>` +
        `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="triage">How to triage</button>` +
        `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="record">Save as a record</button>` +
        (a.status !== 'resolved' && (a.escalation || {}).kind !== 'manual' ? `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="escalate">Escalate</button>` : '') +
        (['low', 'medium'].includes(a.severity) && !['coverage_gap', 'domain_changed'].includes(a.alert_type) ? `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="mute">Mute this type</button>` : '') +
        (a.address ? `<button class="btn secondary" type="button" data-handoff-pick="${e(a.tx_hash && /^(0x)?[0-9a-fA-F]{64}$/.test(a.tx_hash) ? a.tx_hash : a.address)}" data-kind="${a.tx_hash && /^(0x)?[0-9a-fA-F]{64}$/.test(a.tx_hash) ? 'transaction' : 'wallet'}" data-net="${e(a.network)}">Use on other pages</button>` : '') +
        (a.alert_type === 'coverage_gap' && a.status !== 'resolved' && a.watch_id ? `<button class="btn secondary" type="button" data-reconcile="${e(a.watch_id)}">Read missed transfers</button>` : '') +
        (a.case_id ? '' : `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="group">Add to existing case</button>`) + '</div></details>' +
        (a.case_id ? `<button class="btn secondary" type="button" data-open-alert-case="${e(a.case_id)}">Open case</button>` :
          `<button class="btn secondary" type="button" data-al="${e(a.id)}" data-act="case">Create case</button>`) + '</div>'
    ];
  }

  function alertGroups(items) {
    const severityRank = {low: 1, medium: 2, high: 3, critical: 4};
    const groups = new Map();
    items.forEach((alert, index) => {
      const watch = typeof alert.watch_id === 'string' && alert.watch_id ? alert.watch_id : `unavailable:${alert.id || index}`;
      const rule = typeof alert.alert_type === 'string' && alert.alert_type ? alert.alert_type : `unavailable:${alert.id || index}`;
      const key = `${watch}\u0000${rule}`;
      if (!groups.has(key)) groups.set(key, {watch, rule, items: [], severity: 0, newest: 0});
      const group = groups.get(key);
      group.items.push(alert);
      group.severity = Math.max(group.severity, severityRank[alert.severity] || 0);
      const parsed = Date.parse(alert.created_at || '');
      if (Number.isFinite(parsed)) group.newest = Math.max(group.newest, parsed);
    });
    return [...groups.values()].sort((a, b) => b.severity - a.severity || b.newest - a.newest);
  }

  function renderServerPriorityGroups() {
    const state = serverGroupsState;
    if (state.status === 'loading') return '<section class="card" aria-live="polite"><p class="hint">Loading server-side alert groups…</p></section>';
    if (state.status === 'error') return '<section class="card" role="alert"><p class="message error">Server-side alert groups are unavailable or could not be loaded. Check access and retry.</p><button class="btn secondary" type="button" data-reload-server-groups>Retry</button></section>';
    if (state.status === 'empty') return state.offset > 0 && state.groupCount > state.offset
      ? '<section class="card"><p class="empty">No groups on this page. Try the previous page.</p></section>'
      : '<section class="card"><p class="empty">No server-side alert groups are available for the current account.</p></section>';
    if (state.status !== 'loaded') return '<section class="card"><p class="hint">Server groups use persisted, caller-visible alerts and the backend triage method.</p><button class="btn secondary" type="button" data-reload-server-groups>Load server groups</button></section>';
    const cards = state.items.map(group => {
      const id = typeof group.group_id === 'string' && /^[0-9a-f]{64}$/.test(group.group_id) ? group.group_id : '';
      const components = group.priority_components && typeof group.priority_components === 'object'
        ? Object.entries(group.priority_components).map(([name, value]) => {
            const points = Number(value && value.points);
            return '<li>' + e(name) + ': ' + (Number.isFinite(points) ? points : 0) + ' points</li>';
          }).join('') : '';
      const counts = group.status_counts && typeof group.status_counts === 'object'
        ? ['open', 'acknowledged', 'resolved'].map(key => e(key) + ': ' + Math.max(0, Number(group.status_counts[key] || 0))).join(' · ') : 'Status counts unavailable';
      const overridden = group.analyst_override && typeof group.analyst_override.priority === 'string';
      const effective = typeof group.effective_priority === 'string' ? group.effective_priority : group.suggested_priority;
      const latest = typeof group.latest_alert_id === 'string' && /^[0-9a-f-]{36}$/i.test(group.latest_alert_id)
        ? '<button class="btn secondary" type="button" data-focus-group-alert="' + e(group.latest_alert_id) + '">Open latest alert</button>' : '';
      const overrideForm = id ? '<form class="formrow" data-priority-override-form="' + e(id) + '">' +
        '<label class="hint">Analyst priority override <select class="field" name="priority" aria-label="Override priority">' +
        ['low', 'medium', 'high', 'critical'].map(priority => '<option value="' + priority + '"' + (priority === effective ? ' selected' : '') + '>' + priority + '</option>').join('') +
        '</select></label><textarea class="field" name="rationale" maxlength="2000" required aria-label="Override rationale" placeholder="Explain why the suggested priority should change"></textarea>' +
        '<button class="btn secondary" type="submit">Append override to audit log</button></form>' : '<p class="hint">Override unavailable: group identifier is invalid.</p>';
      return '<article class="card" data-alert-group="' + e(id) + '">' +
        '<h3>Watch ' + e(group.watch_id || 'unavailable') + ' · rule ' + e(group.rule || 'unavailable') + '</h3>' +
        '<p><strong>Triage score: ' + Math.max(0, Math.min(100, Number(group.priority_score || 0))) + '/100</strong> · suggested ' +
        e(group.suggested_priority || 'unknown') + ' · ' + (overridden ? 'analyst override: ' : 'effective: ') + e(effective || 'unknown') + '</p>' +
        '<p class="hint">Observed severity: ' + e(group.highest_severity || 'unknown') + ' · alerts: ' +
        Math.max(0, Number(group.alert_count || 0)) + ' · ' + counts + '</p>' +
        (components ? '<details><summary>Explain score components</summary><ul>' + components + '</ul></details>' : '') +
        '<p class="hint">' + e(group.priority_limitations || 'Triage heuristic only; not a risk score or attribution.') + '</p>' +
        latest + overrideForm + '</article>';
    }).join('');
    const pagination = '<div class="formrow">' +
      '<button class="btn secondary" type="button" data-group-page-offset="' + Math.max(0, state.offset - 50) + '"' +
      (state.offset <= 0 ? ' disabled' : '') + '>Previous groups</button>' +
      '<span class="hint">Showing ' + state.items.length + ' of ' + Math.max(0, Number(state.groupCount || 0)) + ' visible groups</span>' +
      '<button class="btn secondary" type="button" data-group-page-offset="' + e(state.nextOffset) + '"' +
      (!state.hasMore || !Number.isInteger(state.nextOffset) ? ' disabled' : '') + '>Next groups</button></div>';
    return '<section class="card" aria-label="Server-side monitoring priority groups"><p class="hint">Server-grouped persisted alerts. Scores are explainable triage heuristics, not risk scores or attribution. Amounts are not valued across assets.</p>' +
      (cards || '<p class="empty">No groups on this page.</p>') + pagination + '</section>';
  }

  async function loadServerPriorityGroups(offset = 0) {
    serverGroupsState = {...serverGroupsState, status: 'loading', offset, items: [], hasMore: false, nextOffset: null};
    renderAlertRows(currentAlertItems);
    try {
      const params = new URLSearchParams({limit: '50', offset: String(Math.max(0, Number(offset) || 0))});
      const result = await api('/api/v1/monitoring/alert-groups?' + params.toString());
      if (!result || !Array.isArray(result.items)) throw new Error('invalid response');
      serverGroupsState = {
        status: result.items.length ? 'loaded' : 'empty',
        items: result.items,
        hasMore: result.has_more === true,
        nextOffset: Number.isInteger(result.next_offset) ? result.next_offset : null,
        offset: Number.isInteger(result.offset) ? result.offset : Math.max(0, Number(offset) || 0),
        groupCount: Number.isFinite(Number(result.group_count)) ? Number(result.group_count) : result.items.length
      };
    } catch (_) {
      serverGroupsState = {...serverGroupsState, status: 'error', items: [], hasMore: false, nextOffset: null};
    }
    renderAlertRows(currentAlertItems);
  }

  async function submitPriorityOverride(form) {
    const groupId = form.dataset.priorityOverrideForm || '';
    const priority = (form.elements.priority && form.elements.priority.value || '').trim();
    const rationale = (form.elements.rationale && form.elements.rationale.value || '').trim();
    if (!/^[0-9a-f]{64}$/.test(groupId) || !['low', 'medium', 'high', 'critical'].includes(priority) || !rationale) {
      notify('Choose a priority and enter an analyst rationale.', 'error');
      return;
    }
    try {
      await api('/api/v1/monitoring/alert-groups/' + encodeURIComponent(groupId) + '/priority-override', {
        method: 'POST', body: JSON.stringify({priority, rationale})
      });
      notify('Analyst priority override recorded.', 'success');
      await loadServerPriorityGroups(serverGroupsState.offset);
    } catch (_) {
      notify('The override could not be recorded. Check group visibility and try again.', 'error');
    }
  }

  function bulkControls() {
    return `<div class="formrow">
      <select class="field" id="alBulkAction" aria-label="Action for selected alerts">
        <option value="">Choose an action</option>
        <option value="acknowledged">Acknowledge</option>
        <option value="resolved">Resolve</option>
        <option value="open">Reopen</option>
        ${(assignees || []).map(x => `<option value="assign:${e(x.email)}">Assign to ${e(x.email)}</option>`).join('')}
      </select>
      <select class="field" id="alBulkOutcome" aria-label="Outcome, needed to resolve"><option value="">Outcome, to resolve</option>${Object.entries(OUTCOMES).map(([k, v]) => `<option value="${k}">${e(v)}</option>`).join('')}</select>
      <input class="field" id="alBulkReason" maxlength="1000" placeholder="Reason, to resolve" aria-label="Reason, needed to resolve">
      <button type="button" class="btn secondary" data-apply-bulk>Apply to selected alerts</button>
      <span class="hint">Selection covers this page only and clears on refresh.</span>
    </div>`;
  }

  // Final roadmap M03-09: an alert of medium severity or higher is closed with what it turned out to be, and why.
  const OUTCOMES = {confirmed: 'Confirmed: it needed the review', false_positive: 'False positive: nothing of concern', undetermined: 'Could not be decided'};
  const outcomeFields = () => `<select class="field" name="outcome" required aria-label="What the alert turned out to be"><option value="">What did it turn out to be?</option>${Object.entries(OUTCOMES).map(([k, v]) => `<option value="${k}">${e(v)}</option>`).join('')}</select>` +
    '<input class="field" name="reason" minlength="5" maxlength="1000" required placeholder="Why, in a few words" aria-label="Reason" style="flex:1;min-width:220px">';
  const resolveFormHtml = id => `<form class="formrow" data-resolve-form="${e(id)}">${outcomeFields()}<button class="btn secondary" type="submit">Resolve</button></form><p class="hint">The outcome and its reason are kept with the alert. Every later change is kept too.</p>`;
  function showResolveForm(id) {
    const box = document.querySelector(`[data-alc="${CSS.escape(id)}"]`);
    if (box) { box.classList.remove('hidden'); box.innerHTML = resolveFormHtml(id); }
  }
  async function submitResolve(form) {
    try {
      await api(`/api/v1/monitoring/alerts/${encodeURIComponent(form.dataset.resolveForm)}`, {method: 'PATCH', body: JSON.stringify({status: 'resolved', outcome: form.elements.outcome.value, reason: form.elements.reason.value.trim()})});
      notify('Alert resolved.', 'success'); loadAlerts();
    } catch (err) { notify(err.message, 'error'); }
  }

  async function applyBulk(button) {
    const ids = new Set(Array.from($('alTable').querySelectorAll('[data-bulk-id]:checked'), x => x.dataset.bulkId));
    const alerts = currentAlertItems.filter(a => ids.has(a.id)).map(({id, updated_at}) => ({id, updated_at}));
    const action = $('alBulkAction').value;
    if (!alerts.length || !action) return notify('Select alerts and an action first.', 'error');
    const changes = action.startsWith('assign:') ? {assigned_to: action.slice(7)} : {status: action};
    if (action === 'resolved') {
      const outcome = $('alBulkOutcome') ? $('alBulkOutcome').value : '', reason = $('alBulkReason') ? $('alBulkReason').value.trim() : '';
      if (outcome && reason.length >= 5) Object.assign(changes, {outcome, reason});
      else if (currentAlertItems.some(a => ids.has(a.id) && a.severity !== 'low')) return notify('Choose what the alerts turned out to be, and say why (at least 5 characters).', 'error');
    }
    const summary = changes.assigned_to ? 'Assign to ' + changes.assigned_to : 'Set status to ' + action;
    if (!window.confirm(`${summary} for ${alerts.length} selected alert(s)?`)) return;
    button.disabled = true;
    try {
      const result = await api('/api/v1/monitoring/alerts/bulk', {method: 'POST', body: JSON.stringify({alerts, changes})});
      notify(`Updated ${result.batch_size} alert(s).`, 'success');
      await loadAlerts(true);
    } catch (err) { notify(err.message, 'error'); }
    finally { button.disabled = false; }
  }

  function renderAlertRows(items) {
    currentAlertItems = Array.isArray(items) ? items : [];
    const groups = groupAlerts ? alertGroups(currentAlertItems) : currentAlertItems.map((item, index) => ({
      watch: '', rule: '', items: [item], severity: 0, newest: 0, index
    }));
    const rows = [];
    groups.forEach(group => {
      if (groupAlerts) rows.push([
        `<strong>${group.items.length} alert${group.items.length === 1 ? '' : 's'}</strong> · watch ${e(group.watch)} · rule ${e(group.rule)} · highest server severity ${e(group.items.reduce((best, item) => ( {low:1,medium:2,high:3,critical:4}[item.severity] || 0) > ({low:1,medium:2,high:3,critical:4}[best] || 0) ? item.severity : best, 'low'))}`,
        '', '', '', '', '', '', ''
      ]);
      group.items.forEach(alert => rows.push(alertRow(alert)));
    });
    const toggle = `<div class="formrow" style="margin-bottom:8px"><button class="btn secondary" type="button" data-group-alerts aria-pressed="${groupAlerts ? 'true' : 'false'}">${groupAlerts ? 'Show individual alerts' : 'Group current page by watch and rule'}</button><span class="hint">Grouping covers only this loaded page and is a display aid; no additional priority score is calculated. Server triage groups use persisted alerts and explain their inputs.</span><button class="btn secondary" type="button" data-server-priority-groups aria-pressed="${serverGroupsOpen ? 'true' : 'false'}">${serverGroupsOpen ? 'Hide server priority groups' : 'Load server priority groups'}</button></div>`;
    const serverPanel = serverGroupsOpen ? renderServerPriorityGroups() : '';
    $('alTable').innerHTML = toggle + serverPanel + (rows.length ? bulkControls() : '') + (rows.length ? table(['Raised', 'Severity', 'Alert', 'Address', 'Transaction', 'Status', 'Owner', 'Actions'], rows) : '<div class="empty">No alerts on this page</div>');
  }
  // A link in an alert email (?alert=<id>#watchlist) opens that one alert with its actions (acknowledge, assign,
  // comment, create or open its case). "Show all alerts" returns to the normal list.
  let focusAlert = /^[0-9a-f-]{36}$/i.test(new URLSearchParams(location.search).get('alert') || '') ? new URLSearchParams(location.search).get('alert') : null;
  // S6.10: earlier-assessed addresses later added to a sanctions list (no watch needed).
  function noticesHtml(items) {
    if (!(items || []).length) return '';
    return '<div class="message error" role="status"><b>Newly sanctioned addresses your organisation assessed earlier (' + items.length + ')</b>' +
      '<ul>' + items.map(n => `<li>${e(n.network)} <span class="mono">${e(n.address)}</span> · ${e(n.entity_name || 'designated entity')} · last assessed ${e(n.last_assessed_at || 'unknown')} ` +
        `<button class="btn secondary" type="button" data-dn-ack="${e(n.id)}">Reviewed</button></li>`).join('') +
      '</ul><small>Re-screen them and review any decision based on the earlier result.</small></div>';
  }

  async function loadNotices() {
    if (!$('dnNotices')) return;
    try { $('dnNotices').innerHTML = noticesHtml((await api('/api/v1/monitoring/designation-notices')).items); }
    catch (err) { $('dnNotices').innerHTML = ''; }
  }

  // Used by alertcampaigns.js: open one alert, or (null) read the list again.
  globalThis.openAlert = id => { if (id && /^[0-9a-f-]{36}$/i.test(id)) focusAlert = id; loadAlerts(true); };

  async function loadAlerts(reset = false) {
    loadNotices();
    globalThis.loadAlertCampaigns?.();
    try {
      if (focusAlert) {
        let one;
        try { one = await api('/api/v1/monitoring/alerts/' + encodeURIComponent(focusAlert)); } catch (err) { one = null; }
        $('alPagination').innerHTML = '<span class="hint">' + (one ? 'Showing one alert.' : 'That alert was not found or is not yours.') +
          '</span> <button class="btn secondary" type="button" id="alShowAll">Show all alerts</button>';
        $('alShowAll').addEventListener('click', () => {
          focusAlert = null; history.replaceState(null, '', location.pathname + location.hash); loadAlerts(true);
        });
        if (one) { renderAlertRows([one]); const row = $('alTable'); if (row) row.scrollIntoView({block: 'start'}); }
        else $('alTable').innerHTML = '<div class="empty">No alert to show</div>';
        return;
      }
      if (reset) { alertCursor = null; alertCursorStack = []; }
      const st = $('alStatus').value;
      const params = new URLSearchParams({limit: '50'});
      if (st === 'overdue') params.set('overdue', 'true'); else if (st) params.set('status', st);
      if ($('alSeverity').value) params.set('severity', $('alSeverity').value);
      if ($('alAssigned').value) params.set('assigned', $('alAssigned').value);
      if (!assignees) {
        try { assignees = (await api('/api/v1/monitoring/assignees')).items || []; }
        catch { assignees = null; } // Keep disposition available and retry assignment on refresh.
      }
      if (alertCursor) params.set('cursor', alertCursor);
      const d = await api('/api/v1/monitoring/alerts?' + params.toString());
      alertHasMore = !!d.has_more;
      $('alPagination').innerHTML = '<button class="btn secondary" type="button" id="alPrev" ' +
        (alertCursorStack.length ? '' : 'disabled') + '>Previous</button><span class="hint">Page ' +
        (alertCursorStack.length + 1) + '</span><button class="btn secondary" type="button" id="alNext" ' +
        (alertHasMore ? '' : 'disabled') + '>Next</button>';
      renderAlertRows(d.items);
      $('alPrev').addEventListener('click', () => {
        alertCursor = alertCursorStack.pop() || null;
        loadAlerts();
      });
      $('alNext').addEventListener('click', () => {
        if (!d.next_cursor) return;
        alertCursorStack.push(alertCursor);
        alertCursor = d.next_cursor;
        loadAlerts();
      });
    } catch (err) { $('alTable').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  function assigneeSelect(a) {
    const current = a.assignee_email || '';
    const list = (assignees || []).slice();
    if (current && !list.some(x => x.email === current)) list.push({email: current});
    return `<select class="field al-assign" data-assign="${e(a.id)}" aria-label="Assign alert">` +
      `<option value=""${current ? '' : ' selected'}>Unassigned</option>` +
      list.map(x => `<option value="${e(x.email)}"${x.email === current ? ' selected' : ''}>${e(x.self ? 'Me (' + x.email + ')' : x.email)}</option>`).join('') +
      '</select>';
  }

  // Mutes end by themselves, need a reason and never hide the record (S6.9.04).
  function muteFormHtml(id) {
    return `<form class="formrow" data-mute-form="${e(id)}"><label>Mute for <select class="field" name="days"><option value="1">1 day</option><option value="7" selected>7 days</option><option value="30">30 days</option></select></label>` +
      `<input class="field" name="reason" minlength="5" maxlength="500" required placeholder="Reason, for example: known payroll wallet" aria-label="Reason for the mute" style="flex:1;min-width:220px">` +
      `<button class="btn secondary" type="submit">Mute</button></form><p class="hint">Applies to this alert type on this wallet only. New alerts are still recorded as resolved, without a notification.</p>`;
  }

  function mutesHtml(items) {
    if (!items.length) return '';
    return `<details><summary>Active mutes (${items.length})</summary><ul>` + items.map(m =>
      `<li>${e(m.alert_type.replaceAll('_', ' '))} · ${e(m.network)} <span class="mono">${e(m.address)}</span> until ${e(fmtTime(m.muted_until))}. ${e(m.reason)} (${e(m.created_by)}). ${Number(m.muted_alerts) || 0} muted so far. ` +
      `<button class="btn secondary" type="button" data-unmute="${e(m.watch_id)}" data-unmute-type="${e(m.alert_type)}">Remove mute</button></li>`).join('') + '</ul></details>';
  }

  async function loadMutes() {
    let box = $('alMutes');
    if (!box) {
      $('alTable').insertAdjacentHTML('beforebegin', '<div id="alMutes"></div>');
      box = $('alMutes');
      if (!box) return;
      box.addEventListener('click', async ev => {
        const b = ev.target.closest('[data-unmute]');
        if (!b) return;
        b.disabled = true;
        try { await api(`/api/v1/monitoring/mutes/${encodeURIComponent(b.dataset.unmute)}/${encodeURIComponent(b.dataset.unmuteType)}`, {method: 'DELETE'}); notify('Mute removed.', 'success'); }
        catch (err) { notify(err.message, 'error'); }
        loadMutes();
      });
    }
    try { box.innerHTML = mutesHtml((await api('/api/v1/monitoring/mutes')).items || []); }
    catch (err) { box.innerHTML = `<p class="hint">Active mutes could not be loaded: ${e(err.message)}</p>`; }
  }

  function showEscalateForm(id) {
    const box = document.querySelector(`[data-alc="${CSS.escape(id)}"]`);
    if (!box) return;
    box.classList.remove('hidden');
    box.innerHTML = `<form class="formrow" data-escalate-form="${e(id)}"><input class="field" name="reason" minlength="5" maxlength="300" required placeholder="Why this needs attention now" aria-label="Reason for escalating" style="flex:1;min-width:220px"><button class="btn secondary" type="submit">Escalate</button></form><p class="hint">Marks the alert for the Super Admin and the people working on it. It does not change the alert or any score.</p>`;
  }

  async function submitEscalation(form) {
    try {
      await api(`/api/v1/monitoring/alerts/${encodeURIComponent(form.dataset.escalateForm)}/escalate`, {method: 'POST', body: JSON.stringify({reason: form.elements.reason.value.trim()})});
      notify('Alert escalated.', 'success'); loadAlerts();
    } catch (err) { notify(err.message, 'error'); }
  }

  // S8.11.02: put related alerts into one open case. Nothing is grouped until the investigator submits.
  function groupFormHtml(id, d) {
    if (!d.cases.length) return '<p class="hint">No open case you can edit involves this wallet or transaction. Use Create case; later alerts can then be added to it.</p>';
    return `<form data-group-form="${e(id)}"><fieldset style="border:0;padding:0;margin:0"><legend><b>Add to case</b></legend>` +
      d.cases.map((c, i) => `<label style="display:block"><input type="radio" name="case" value="${e(c.id)}"${i ? '' : ' checked'}> ${e(c.title)} <span class="hint">${e(c.id)} · ${e(c.reasons.join('; '))}</span></label>`).join('') + '</fieldset>' +
      (d.alerts.length ? '<fieldset style="border:0;padding:0;margin:8px 0 0"><legend><b>Also add these alerts</b></legend>' + d.alerts.map(a =>
        `<label style="display:block"><input type="checkbox" name="alert" value="${e(a.id)}"> ${e(a.title)} <span class="hint">${e(a.severity)} · ${e(fmtTime(a.created_at))} · ${e(a.reason)}</span></label>`).join('') + '</fieldset>' : '') +
      `<p class="hint">${e(d.note)}</p><button class="btn secondary" type="submit">Add to case</button></form>`;
  }
  async function showGroupForm(id) {
    const box = document.querySelector(`[data-alc="${CSS.escape(id)}"]`);
    if (!box) return;
    box.classList.remove('hidden');
    try { box.innerHTML = groupFormHtml(id, await api(`/api/v1/monitoring/alerts/${encodeURIComponent(id)}/related`)); }
    catch (err) { box.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }
  async function submitGroup(form) {
    const pick = name => [...form.querySelectorAll(`[name="${name}"]:checked`)].map(x => x.value);
    try {
      const r = await api(`/api/v1/monitoring/alerts/${encodeURIComponent(form.dataset.groupForm)}/group`, {method: 'POST', body: JSON.stringify({case_id: pick('case')[0], alert_ids: pick('alert')})});
      notify(`${r.added} alert${r.added === 1 ? '' : 's'} added to case ${r.case_id}.`, 'success');
      loadAlerts();
    } catch (err) { notify(err.message, 'error'); }
  }

  function showMuteForm(id) {
    const box = document.querySelector(`[data-alc="${CSS.escape(id)}"]`);
    if (box) { box.classList.remove('hidden'); box.innerHTML = muteFormHtml(id); }
  }

  async function submitMute(form) {
    const id = form.dataset.muteForm, reason = (form.elements.reason.value || '').trim();
    if (reason.length < 5) return;
    try {
      const m = await api(`/api/v1/monitoring/alerts/${encodeURIComponent(id)}/mute`, {method: 'PUT', body: JSON.stringify({days: Number(form.elements.days.value), reason})});
      form.parentElement.innerHTML = `<p class="hint">Muted until ${e(fmtTime(m.muted_until))}.</p>`;
      loadMutes();
    } catch (err) { notify(err.message, 'error'); }
  }

  function commentsHtml(id, items) {
    return (items.length ? items.map(c => `<div class="al-comment"><b>${e(c.author)}</b> <span class="hint">${e(fmtTime(c.created_at))}</span><div>${e(c.body)}</div></div>`).join('')
      : '<p class="hint">No comments yet.</p>') +
      `<form class="formrow" data-alc-form="${e(id)}"><input class="field" name="body" maxlength="2000" placeholder="Add a comment (what you checked, decision, next step)" aria-label="Comment" style="flex:1;min-width:220px"><button class="btn secondary" type="submit">Add</button></form>`;
  }

  async function toggleComments(id) {
    const box = document.querySelector(`[data-alc="${CSS.escape(id)}"]`);
    if (!box) return;
    if (!box.classList.contains('hidden')) { box.classList.add('hidden'); return; }
    box.classList.remove('hidden');
    box.innerHTML = globalThis.loadingHtml?.('the comments', 2) ?? '<p class=\"hint\">Loading…</p>';
    try { box.innerHTML = commentsHtml(id, (await api(`/api/v1/monitoring/alerts/${id}/comments`)).items || []); }
    catch (err) { box.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function addComment(form) {
    const id = form.dataset.alcForm, input = form.elements.body, body = (input.value || '').trim();
    if (!body) return;
    try {
      const d = await api(`/api/v1/monitoring/alerts/${id}/comments`, {method: 'POST', body: JSON.stringify({body})});
      form.parentElement.innerHTML = commentsHtml(id, d.items || []);
      const btn = document.querySelector(`[data-al="${CSS.escape(id)}"][data-act="comments"]`);
      if (btn) btn.textContent = `Comments (${(d.items || []).length})`;
    } catch (err) { notify(err.message, 'error'); }
  }

  async function assignAlert(id, email) {
    try {
      await api(`/api/v1/monitoring/alerts/${id}`, {method: 'PATCH', body: JSON.stringify({assigned_to: email})});
      notify(email ? `Alert assigned to ${email}.` : 'Alert unassigned.', 'success');
    } catch (err) { notify(err.message, 'error'); loadAlerts(); }
  }

  // S6.19.02: read the window a coverage gap left incomplete; missed transfers go through the normal alert rules.
  async function reconcileWatch(button) {
    button.disabled = true; button.textContent = 'Reading…';
    try {
      const r = await api(`/api/v1/monitoring/watches/${encodeURIComponent(button.dataset.reconcile)}/reconcile`, {method: 'POST'});
      notify(r.window_closed ? `Missed window read (${r.pages_read} page(s), ${r.alerts} new alert(s)); gap resolved.`
        : (r.note || 'The missed window could not be read to its end yet.'), r.window_closed ? 'success' : 'error');
      loadAlerts();
    } catch (err) { notify(err.message, 'error'); button.disabled = false; button.textContent = 'Read missed transfers'; }
  }

  // S9.12: fixed triage checklist for the alert type, shown in the alert's comment area.
  function triageHtml(d) {
    const list = xs => '<ul style="margin:4px 0 8px 18px">' + (xs || []).map(x => `<li>${e(x)}</li>`).join('') + '</ul>';
    return `<p><b>Why this alert:</b> ${e(d.why)}</p><b>Verify first</b>${list(d.verify)}<b>Do not</b>${list(d.do_not)}` +
      `<b>Preserve</b>${list(d.preserve)}<p><b>Escalate:</b> ${e(d.escalate)}</p><p class="hint">${e(d.note)}</p>` +
      `<div class="formrow"><span class="hint">Record the outcome:</span>` +
      ['confirmed', 'false_positive', 'undetermined'].map(o => `<button class="btn secondary" type="button" data-outcome="${o}" data-outcome-alert="${e(d.alert_id)}">` +
        ({confirmed: 'Confirmed', false_positive: 'False positive', undetermined: "Can't tell"}[o]) + '</button>').join('') + '</div>';
  }

  // S11.6.01: analyst outcome for the false-positive register.
  document.addEventListener('click', async ev => {
    const b = ev && ev.target && ev.target.closest && ev.target.closest('[data-outcome]');
    if (!b) return;
    let reason = '';
    if (b.dataset.outcome === 'false_positive') { reason = (prompt('Why is this a false positive?') || '').trim(); if (reason.length < 5) return; }
    try {
      await api(`/api/v1/monitoring/alerts/${encodeURIComponent(b.dataset.outcomeAlert)}/outcome`, {method: 'PUT', body: JSON.stringify({outcome: b.dataset.outcome, reason})});
      notify('Outcome recorded.', 'success');
    } catch (err) { notify(err.message, 'error'); }
  });

  // S6.18: which channels received the alert, attempts and pending retries.
  function deliverySummary(d) {
    const rows = d.deliveries || [], grouped = groupedNote(d.grouped_with);
    if (!rows.length) return grouped || 'No channel delivery for this alert (in-app only, or below every channel\'s severity).';
    return (grouped ? grouped + ' · ' : '') + rows.map(x => x.channel + ': ' + (x.delivered_at ? 'delivered' : x.next_retry_at ? 'failed, retry at ' + x.next_retry_at : 'failed (' + x.status + ')') +
      ' after ' + x.attempts + ' attempt(s)').join(' · ');
  }

  // S6.17.02: a repeat of an open campaign is kept in the app; email and chat were already told by the first alert.
  function groupedNote(g) {
    if (!g || typeof g !== 'object' || typeof g.id !== 'string') return '';
    return 'Email and chat not sent again: this repeats open alert ' + g.id.slice(0, 8) + ' (same ' +
      (g.kind === 'transaction' ? 'transaction' : 'outside address') + '). Webhooks still receive it.';
  }

  // The alert with the rules and the transfer that raised it, as a file whose hash can be checked elsewhere.
  async function saveRecord(id) {
    try {
      const d = await api(`/api/v1/monitoring/alerts/${encodeURIComponent(id)}/record`), a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 1)], {type: 'application/json'})); a.download = `amlpro-alert-${id.slice(0, 8)}.json`; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      const r = d.decision_repeated;
      notify((r.same === true ? 'Record saved. The saved rules give the same alert again. ' : r.same === false ? 'Record saved. The saved rules do not give this alert again. ' : 'Record saved. ') + r.reason, r.same === false ? 'error' : 'success');
    } catch (err) { notify(err.message, 'error'); }
  }

  async function alertAction(id, act) {
    if (act === 'comments') return toggleComments(id);
    if (act === 'mute') return showMuteForm(id);
    if (act === 'resolved' && (currentAlertItems.find(a => a.id === id) || {}).severity !== 'low') return showResolveForm(id);
    if (act === 'record') return saveRecord(id);
    if (act === 'group') return showGroupForm(id);
    if (act === 'escalate') return showEscalateForm(id);
    if (act === 'triage') {
      const box = document.querySelector(`[data-alc="${CSS.escape(id)}"]`);
      if (!box) return;
      box.classList.remove('hidden');
      try { box.innerHTML = triageHtml(await api(`/api/v1/monitoring/alerts/${encodeURIComponent(id)}/triage`)); }
      catch (err) { box.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      return;
    }
    if (act === 'deliveries') {
      try { const d = await api(`/api/v1/monitoring/alerts/${encodeURIComponent(id)}/deliveries`); notify(deliverySummary(d), (d.deliveries || []).every(x => x.delivered_at) ? 'success' : 'error'); }
      catch (err) { notify(err.message, 'error'); }
      return;
    }
    try {
      if (act === 'case') {
        const r = await api(`/api/v1/monitoring/alerts/${id}/case`, {method: 'POST'});
        notify(`Case ${r.case_id} created from the alert.`, 'success');
      } else {
        await api(`/api/v1/monitoring/alerts/${id}`, {method: 'PATCH', body: JSON.stringify({status: act})});
      }
      loadAlerts();
    } catch (err) { notify(err.message, 'error'); }
  }

  const MORE_TARGETS = [['Bridge', 'bridge'], ['Entity', 'entity']];  // S6.13

  async function openRules(id, address) {
    try {
      const r = await api('/api/v1/monitoring/rules/' + id);
      rulesFor = id;
      $('monRulesFor').textContent = address;
      $('mrEnabled').checked = !!r.enabled; if ($('mrPause')) $('mrPause').value = r.pause_reason || ''; $('mrDirection').value = r.direction; $('mrThreshold').value = r.large_threshold || ''; $('mrEnds').value = r.ends_on || '';
      $('monFreshness').textContent = r.last_success_at
        ? 'Last successful check: ' + fmtTime(r.last_success_at) + (r.last_error ? ' · Latest attempt failed: ' + r.last_error : '')
        : (r.last_error ? 'No successful check yet · Latest attempt failed: ' + r.last_error : 'No successful check recorded yet');
      $('mrAssets').value = r.assets || ''; $('mrSanctions').checked = !!r.alert_sanctions; $('mrHighRisk').checked = !!r.alert_high_risk;
      $('mrNewCp').checked = !!r.alert_new_counterparty; $('mrActivity').checked = !!r.alert_activity;
      $('mrPending').checked = !!r.alert_pending;
      $('mrFlagged').checked = r.alert_flagged_inflow !== 0 && r.alert_flagged_inflow !== false; $('mrFlaggedHop').checked = !!r.alert_flagged_hop; $('mrDestinations').checked = r.alert_destinations !== 0 && r.alert_destinations !== false;
      globalThis.customerLimitsUi?.openRules(r);
      // S6.13: extra on-chain targets, offered only where the network supports them.
      try {
        const t = await api('/api/v1/monitoring/watches/' + encodeURIComponent(id) + '/targets');
        $('mrTargetFreezeRow').style.display = t.targets.stablecoin_freeze.available ? '' : 'none';
        $('mrTargetApprovalsRow').style.display = t.targets.approvals.available ? '' : 'none';
        $('mrTargetStableRow').style.display = t.targets.stablecoin_anomaly?.available ? '' : 'none'; $('mrTargetStable').checked = !!t.targets.stablecoin_anomaly?.enabled;
        $('mrTargetDelegationRow').style.display = t.targets.delegation?.available ? '' : 'none'; $('mrTargetDelegation').checked = !!t.targets.delegation?.enabled;
        const control = t.targets.contract_control;
        $('mrTargetControlRow').style.display = control?.available ? '' : 'none'; $('mrTargetControl').checked = !!control?.enabled;
        $('mrTargetControlNote').textContent = control?.enabled ? [control.note, control.last_error && 'Last check failed: ' + control.last_error].filter(Boolean).join(' ') : '';
        const governance = t.targets.governance;
        $('mrTargetGovernanceRow').style.display = governance?.available ? '' : 'none'; $('mrTargetGovernance').checked = !!governance?.enabled;
        $('mrTargetGovernanceNote').textContent = governance?.enabled ? [governance.note, governance.last_error && 'Last check failed: ' + governance.last_error].filter(Boolean).join(' ') : '';
        for (const [name, key] of MORE_TARGETS) {
          const x = t.targets[key];
          $(`mrTarget${name}Row`).style.display = x?.available ? '' : 'none'; $('mrTarget' + name).checked = !!x?.enabled;
          $(`mrTarget${name}Note`).textContent = x?.enabled ? [x.note, x.last_error && 'Last check failed: ' + x.last_error].filter(Boolean).join(' ') : '';
        }
        $('mrTargetFreeze').checked = t.targets.stablecoin_freeze.enabled; $('mrTargetApprovals').checked = t.targets.approvals.enabled;
      } catch (err) { $('mrTargetFreezeRow').style.display = 'none'; $('mrTargetApprovalsRow').style.display = 'none'; $('mrTargetStableRow').style.display = 'none'; $('mrTargetDelegationRow').style.display = 'none'; $('mrTargetControlRow').style.display = 'none'; $('mrTargetControlNote').textContent = ''; $('mrTargetGovernanceRow').style.display = 'none'; $('mrTargetGovernanceNote').textContent = ''; for (const [name] of MORE_TARGETS) { $(`mrTarget${name}Row`).style.display = 'none'; $(`mrTarget${name}Note`).textContent = ''; } }
      if (globalThis.customRulesUi) globalThis.customRulesUi.open(id, $('monCustomRules'));
      $('monRulesMsg').classList.add('hidden');
      $('monRulesCard').style.display = 'block';
      $('monRulesCard').scrollIntoView({behavior: globalThis.amlproScrollBehavior?.() || 'auto'});
    } catch (err) { notify(err.message, 'error'); }
  }

  async function saveRules(ev) {
    ev.preventDefault();
    if (!rulesFor) return;
    try {
      const saved = await api('/api/v1/monitoring/rules/' + rulesFor, {method: 'PUT', body: JSON.stringify({
        enabled: $('mrEnabled').checked, pause_reason: ($('mrPause') && $('mrPause').value.trim()) || null, direction: $('mrDirection').value, large_threshold: $('mrThreshold').value.trim() || null, ends_on: $('mrEnds').value || null,
        assets: $('mrAssets').value.trim(), alert_sanctions: $('mrSanctions').checked, alert_high_risk: $('mrHighRisk').checked,
        alert_new_counterparty: $('mrNewCp').checked, alert_activity: $('mrActivity').checked,
        alert_pending: $('mrPending').checked, alert_flagged_inflow: $('mrFlagged').checked,
        alert_flagged_hop: $('mrFlaggedHop').checked, alert_destinations: $('mrDestinations').checked, inherit: globalThis.customerLimitsUi?.inherit() || []})});
      if (saved?.limits) globalThis.customerLimitsUi?.openRules(saved);
      const freezeShown = $('mrTargetFreezeRow').style.display !== 'none', approvalsShown = $('mrTargetApprovalsRow').style.display !== 'none', stableShown = $('mrTargetStableRow').style.display !== 'none', delegationShown = $('mrTargetDelegationRow').style.display !== 'none', controlShown = $('mrTargetControlRow').style.display !== 'none', governanceShown = $('mrTargetGovernanceRow').style.display !== 'none';
      const more = MORE_TARGETS.map(([name, key]) => [key, $(`mrTarget${name}Row`).style.display !== 'none', $('mrTarget' + name).checked]);
      if (more.some(x => x[1]) || freezeShown || approvalsShown || stableShown || delegationShown || controlShown || governanceShown) {
        await api('/api/v1/monitoring/watches/' + encodeURIComponent(rulesFor) + '/targets', {method: 'PUT', body: JSON.stringify({
          stablecoin_freeze: freezeShown && $('mrTargetFreeze').checked, approvals: approvalsShown && $('mrTargetApprovals').checked, stablecoin_anomaly: stableShown && $('mrTargetStable').checked, delegation: delegationShown && $('mrTargetDelegation').checked, contract_control: controlShown && $('mrTargetControl').checked, governance: governanceShown && $('mrTargetGovernance').checked,
          ...Object.fromEntries(more.map(([key, shown, on]) => [key, shown && on]))})});
      }
      msg($('monRulesMsg'), 'Rules saved.', 'success');
    } catch (err) { msg($('monRulesMsg'), err.message, 'error'); }
  }

  async function runNow() {
    const b = $('monRun'); b.disabled = true; b.textContent = 'Checking…';
    try {
      const r = await api('/api/v1/monitoring/run', {method: 'POST'});
      const summary = [`${r.checked} address(es) checked`, `${r.alerts} new alert(s)`];
      if (r.errors) summary.push(`${r.errors} could not be checked`);
      if (r.coverage_gaps) summary.push(`${r.coverage_gaps} with incomplete history`);
      notify(summary.join(' · '), r.alerts || r.errors || r.coverage_gaps ? 'error' : 'success');
    } catch (err) { notify(err.message, 'error'); }
    finally { b.disabled = false; b.textContent = 'Check now'; loadAlerts(); loadStatus(); }
  }

  // S6.19.03: the last 24 hours on the caller's watched wallets, from AMLPro's own records.
  function digestHtml(d) {
    if (!d) return '';
    const s = d.new_by_severity || {};
    return '<b>Last ' + escapeHtml(d.period_hours) + ' hours:</b> ' + escapeHtml(d.new_alerts) + ' new alert(s) (critical ' + escapeHtml(s.critical || 0) +
      ', high ' + escapeHtml(s.high || 0) + ', medium ' + escapeHtml(s.medium || 0) + ', low ' + escapeHtml(s.low || 0) + ') on ' +
      escapeHtml(d.watches) + ' watched wallet(s); ' + escapeHtml(d.open_alerts) + ' open.' +
      ((d.failing_watches || []).length ? ' ' + escapeHtml(d.failing_watches.length) + ' watch check(s) failing.' : '') +
      ' <span>' + escapeHtml(d.note || '') + '</span>';
  }

  async function loadPrefs() {
    try {
      const p = await api('/api/v1/monitoring/preferences');
      $('npEmail').checked = p.email_enabled; $('npSeverity').value = p.min_severity; $('npNote').textContent = p.note;
      if ($('npDigest')) $('npDigest').checked = !!p.digest_enabled;
    } catch (err) { $('npNote').textContent = err.message; }
    try { if ($('npDigestView')) $('npDigestView').innerHTML = digestHtml(await api('/api/v1/monitoring/digest')); } catch (err) { /* the digest is optional */ }
  }

  async function savePrefs(ev) {
    ev.preventDefault();
    try {
      const p = await api('/api/v1/monitoring/preferences', {method: 'PUT', body: JSON.stringify({email_enabled: $('npEmail').checked, min_severity: $('npSeverity').value, digest_enabled: !!($('npDigest') && $('npDigest').checked)})});
      $('npNote').textContent = 'Saved. ' + p.note;
    } catch (err) { notify(err.message, 'error'); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('alTable').addEventListener('click', ev => {
      const bulk = ev.target.closest('[data-apply-bulk]');
      if (bulk) return applyBulk(bulk);
      const groupToggle = ev.target.closest('[data-group-alerts]');
      if (groupToggle) { groupAlerts = !groupAlerts; renderAlertRows(currentAlertItems); return; }
      const serverToggle = ev.target.closest('[data-server-priority-groups]');
      if (serverToggle) { serverGroupsOpen = !serverGroupsOpen; if (serverGroupsOpen) loadServerPriorityGroups(0); else renderAlertRows(currentAlertItems); return; }
      const reloadGroups = ev.target.closest('[data-reload-server-groups]');
      if (reloadGroups) { loadServerPriorityGroups(serverGroupsState.offset); return; }
      const groupPage = ev.target.closest('[data-group-page-offset]');
      if (groupPage && !groupPage.disabled) { loadServerPriorityGroups(Number(groupPage.dataset.groupPageOffset)); return; }
      const groupAlert = ev.target.closest('[data-focus-group-alert]');
      if (groupAlert && /^[0-9a-f-]{36}$/i.test(groupAlert.dataset.focusGroupAlert || '')) { focusAlert = groupAlert.dataset.focusGroupAlert; loadAlerts(true); return; }
      const linked = ev.target.closest('[data-open-alert-case]');
      if (linked) {
        location.hash = '#cases';
        $('caseDetail').classList.add('hidden');
        openCase(linked.dataset.openAlertCase);
        return;
      }
      const reconcileBtn = ev.target.closest('[data-reconcile]');
      if (reconcileBtn) return reconcileWatch(reconcileBtn);
      const action = ev.target.closest('[data-al]');
      if (action) alertAction(action.dataset.al, action.dataset.act);
    });
    if ($('dnNotices')) $('dnNotices').addEventListener('click', async ev => {
      const b = ev.target.closest('[data-dn-ack]');
      if (!b) return;
      try { await api(`/api/v1/monitoring/designation-notices/${encodeURIComponent(b.dataset.dnAck)}/acknowledge`, {method: 'POST'}); loadNotices(); }
      catch (err) { notify(err.message, 'error'); }
    });
    $('alTable').addEventListener('change', ev => {
      const sel = ev.target.closest && ev.target.closest('[data-assign]');
      if (sel) assignAlert(sel.dataset.assign, sel.value);
    });
    $('alTable').addEventListener('submit', ev => {
      const override = ev.target.closest && ev.target.closest('[data-priority-override-form]');
      if (override && override.dataset && typeof override.dataset.priorityOverrideForm === 'string') { ev.preventDefault(); submitPriorityOverride(override); return; }
      const up = ev.target.closest && ev.target.closest('[data-escalate-form]');
      if (up && up.dataset && typeof up.dataset.escalateForm === 'string') { ev.preventDefault(); submitEscalation(up); return; }
      const closing = ev.target.closest && ev.target.closest('[data-resolve-form]');
      if (closing && closing.dataset && typeof closing.dataset.resolveForm === 'string') { ev.preventDefault(); submitResolve(closing); return; }
      const grouped = ev.target.closest && ev.target.closest('[data-group-form]');
      if (grouped && grouped.dataset && typeof grouped.dataset.groupForm === 'string') { ev.preventDefault(); submitGroup(grouped); return; }
      const mute = ev.target.closest && ev.target.closest('[data-mute-form]');
      if (mute && mute.dataset && typeof mute.dataset.muteForm === 'string') { ev.preventDefault(); submitMute(mute); return; }
      const form = ev.target.closest && ev.target.closest('[data-alc-form]');
      if (form) { ev.preventDefault(); addComment(form); }
    });
    $('alSeverity').addEventListener('change', () => loadAlerts(true));
    $('alAssigned').addEventListener('change', () => loadAlerts(true));
    $('wlTable').addEventListener('click', ev => { const b = ev.target.closest('[data-wlrules]'); if (b) openRules(b.dataset.wlrules, b.dataset.addr); });
    $('monRulesForm').addEventListener('submit', saveRules);
    $('monRun').addEventListener('click', runNow);
    $('alStatus').addEventListener('change', () => loadAlerts(true));
    $('npForm').addEventListener('submit', savePrefs);
    const onPage = () => { if ((location.hash || '').slice(1) === 'watchlist' && signedInUser) { loadStatus(); loadAlerts(); loadMutes(); loadPrefs(); if (window.loadAlertChannels) window.loadAlertChannels(); if (window.sharedWatchesUi) window.sharedWatchesUi.load(); } };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
})();
