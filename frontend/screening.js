// AMLPro: address screening page (section 15).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let last = null, lastTx = null;
  const screeningStyles = new Map([
    ['Official Sanctions Match', 'b-bad'],
    ['Verified Illicit Attribution', 'b-bad'],
    ['High-Risk Exposure', 'b-bad'],
    ['Suspicious / Under Review', 'b-warn'],
    ['Insufficient Data', 'b-warn'],
    ['No Direct Match Found', 'b-ok']
  ]);

  function screeningBadge(status, count) {
    const style = screeningStyles.get(status) || 'b-warn';
    const label = screeningStyles.has(status) ? status :
      (typeof status === 'string' && status.trim() ? 'Unrecognized result: ' + status : 'Result unavailable');
    const suffix = count === undefined ? '' : ': ' + e(String(count));
    return '<span class="badge ' + style + '">' + e(label) + suffix + '</span>';
  }

  function sourceLink(label, url) {
    if (url) {
      try {
        const parsed = new URL(url);
        if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
          return `<a class="link" href="${e(parsed.href)}" target="_blank" rel="noopener">${e(label)}</a>`;
        }
      } catch { /* Render the source label when the URL is invalid. */ }
    }
    return e(label);
  }

  function csvCell(value) {
    const text = String(value ?? '');
    return csvEscape(/^(?:[\t\r\n]|\s*[=+\-@＝＋－＠])/.test(text) ? "'" + text : text);
  }

  const snapshotColumns = ['sanctions_snapshot_id', 'sanctions_snapshot_source', 'sanctions_snapshot_sha256',
    'sanctions_snapshot_retrieved_at', 'sanctions_snapshot_status'];

  const syncColumns = ['sanctions_last_successful_sync', 'sanctions_last_failed_sync', 'sanctions_freshness_warning'];

  function syncCells(sanctions) {
    const sync = sanctions.sync_status;
    if (!sync?.last_successful_sync && !sync?.last_failed_sync && !sync?.warning) {
      return ['', '', 'Sync metadata unavailable'];
    }
    return [sync.last_successful_sync || 'unavailable', sync.last_failed_sync, sync.warning];
  }

  function freshnessStatus(sanctions) {
    const version = sanctions?.dataset_version;
    const sync = sanctions?.sync_status;
    if (sanctions?.dataset_available === false || !version?.id) return 'unavailable';
    if (sanctions.dataset_stale === true) return 'stale';
    if (sanctions.dataset_available !== true || sanctions.dataset_stale !== false ||
        sync?.version_id !== version.id || typeof sync.last_successful_sync !== 'string' ||
        !Number.isFinite(Date.parse(sync.last_successful_sync)) ||
        sync.last_successful_sync !== version.retrieved_at ||
        !Number.isFinite(sync.age_hours) || sync.age_hours < 0) return 'freshness unverified';
    if (sync.warning || sync.last_failed_sync) return 'freshness warning';
    // Only an explicit absence of API warnings can support a current label.
    return sync.warning === null && sync.last_failed_sync === null ? 'current' : 'freshness unverified';
  }

  function freshnessIndicator(sanctions) {
    const status = freshnessStatus(sanctions);
    const failed = sanctions?.sync_status?.last_failed_sync ? ' · Latest sync failed' : '';
    return `<span class="${status === 'current' ? 'hint' : 'notice'}">OFAC SDN list at screening: ${status}${failed}</span>`;
  }

  function snapshotCells(sanctions) {
    const version = sanctions.dataset_version || {};
    const status = freshnessStatus(sanctions);
    return [version.id, version.source, version.sha256, version.retrieved_at, status];
  }

  function matchBasis(address, match, kind) {
    if (kind === 'potential') return 'Possible cross-network EVM address match';
    if (kind === 'historical') return 'Historical address match; removed from the active snapshot';
    const shown = String(address || ''), listed = String(match.address || '');
    if (shown && shown === listed) return 'Exact address match for this network';
    if (shown && listed && shown.toLowerCase() === listed.toLowerCase()) {
      return 'Case-normalized address-key match for this network';
    }
    return 'Address-key match for this network';
  }

  function sanctionsEvidence(address, sanctions) {
    const s = sanctions || {};
    const version = s.dataset_version || {};
    const groups = [
      ['Address listed for this network', s.confirmed, 'confirmed'],
      ['Potential match', s.potential, 'potential'],
      ['Historical match', s.historical, 'historical'],
    ];
    const records = [];
    let incomplete = false;
    for (const [label, matches, kind] of groups) {
      if (!Array.isArray(matches)) { incomplete = true; continue; }
      for (const match of matches) {
        if (!match || typeof match.address !== 'string' || !match.address.trim()) {
          incomplete = true;
          continue;
        }
        records.push({label, match, kind});
      }
    }
    const listedDate = version.publish_date || version.publication_date;
    const hasSnapshot = Boolean(version.id) && s.dataset_available !== false;
    const canReportEmpty = hasSnapshot && s.dataset_stale === false && s.classification === 'No match found';
    const snapshot = [
      version.source,
      listedDate ? 'published ' + listedDate : '',
      version.retrieved_at ? 'retrieved ' + fmtTime(version.retrieved_at) : '',
      version.id ? 'snapshot ' + version.id : '',
    ].filter(Boolean).map(e).join(' · ');
    const details = records.map(({label, match, kind}) => {
      const networks = Array.isArray(match.listed_networks) ? match.listed_networks.join(', ') : '';
      const programs = Array.isArray(match.programs) ? match.programs.join(', ') : '';
      const removed = match.removed_version ? 'removed in snapshot ' + match.removed_version : '';
      return '<article class="sanctions-match">' +
        '<h4>' + e(label) + '</h4>' +
        '<p><b>Basis:</b> ' + e(matchBasis(address, match, kind)) + '</p>' +
        (match.last_version ? '<p><b>Last listed in snapshot:</b> ' + e(match.last_version) + '</p>' : '') +
        (match.address ? '<p><b>Listed address:</b> ' + e(match.address) + '</p>' : '') +
        (match.entity_name ? '<p><b>Listed name (source text):</b> ' + e(match.entity_name) + '</p>' : '') +
        (networks ? '<p><b>Networks listed:</b> ' + e(networks) + '</p>' : '') +
        (match.reason ? '<p><b>Why potential:</b> ' + e(match.reason) + '</p>' : '') +
        (programs ? '<p><b>Programs:</b> ' + e(programs) + '</p>' : '') +
        (removed ? '<p>' + e(removed) + '</p>' : '') +
        (match.source || match.source_url ? '<p><b>Source:</b> ' + sourceLink(match.source || 'Open source', match.source_url) + '</p>' : '<p><b>Source:</b> unavailable</p>') +
        '</article>';
    }).join('');
    const review = records.some(record => record.kind === 'potential')
      ? 'Potential match; analyst review is required. No analyst disposition is recorded in this screening result.'
      : 'This automated match classification is not an analyst disposition; no human review decision is recorded here.';
    return '<section class="sanctions-evidence" aria-label="Sanctions evidence">' +
      '<h3>Sanctions evidence (separate from risk score)</h3>' +
      '<p><b>Match classification:</b> ' + e(s.classification || 'Unavailable') + '</p>' +
      '<p><b>Analyst disposition:</b> ' + e(review) + '</p>' +
      (snapshot ? '<p><b>OFAC snapshot:</b> ' + snapshot + '</p>' : '<p><b>OFAC snapshot:</b> unavailable</p>') +
      details +
      (incomplete ? '<p class="message error">Some sanctions match records are missing or malformed. Review the source before relying on this result.</p>' : '') +
      (!hasSnapshot ? '<p>OFAC screening could not be assessed because no verified snapshot is available.</p>'
        : details || incomplete ? ''
        : canReportEmpty ? '<p>No exact, potential or historical address match was returned in this list snapshot. No match does not establish safety.</p>'
        : '<p>A current no-match determination is unavailable. Check list freshness and match details.</p>') +
      '</section>';
  }

  function sanctionsSyncStatus(status) {
    const s = status || {};
    const hasStatus = Boolean(s.last_successful_sync || s.last_failed_sync || s.warning);
    const ageValue = s.age_hours;
    const age = Number.isFinite(ageValue) && ageValue >= 0
      ? ageValue + (ageValue === 1 ? ' hour' : ' hours')
      : 'unavailable';
    const warning = s.warning
      ? '<p class="notice" role="note"><b>Freshness warning:</b> ' + e(s.warning) + '</p>'
      : '<p class="hint">No freshness warning was reported by the API.</p>';
    return '<section class="sanctions-sync" aria-label="Sanctions list synchronization status">' +
      '<h4>OFAC SDN source and freshness</h4>' +
      (hasStatus
        ? '<p><b>Source:</b> ' + e(s.source || 'unavailable') +
          ' · <b>Version:</b> ' + e(s.version_id || 'unavailable') + '</p>' +
          '<p><b>Publication date:</b> ' + e(s.publication_date || 'unavailable') +
          ' · <b>Last successful sync:</b> ' + e(s.last_successful_sync ? fmtTime(s.last_successful_sync) : 'unavailable') +
          ' · <b>Age at screening:</b> ' + e(age) + '</p>' +
          '<p><b>Latest failed sync:</b> ' + e(s.last_failed_sync ? fmtTime(s.last_failed_sync) : 'none recorded') + '</p>' + warning
        : '<p class="hint">Sync metadata is unavailable in this API response; freshness cannot be verified.</p>') +
      '</section>';
  }

  // S6.19.04: opt-in monitoring straight from a screening result (adds a normal watch; nothing is watched by default).
  function monitorButton(net, address) {
    return `<p><button class="btn secondary" type="button" data-sc-watch="${e(address)}" data-sc-net="${e(net)}">Monitor this wallet</button> ` +
      '<span class="hint">Adds it to your watchlist: new activity, risky counterparties and new sanctions designations raise alerts.</span></p>';
  }

  async function startMonitoring(button) {
    button.disabled = true;
    try {
      const r = await api('/api/v1/workspace/watchlist', {method: 'POST', body: JSON.stringify({network: button.dataset.scNet, address: button.dataset.scWatch, kind: 'watch'})});
      button.textContent = 'Monitoring';
      notify('Monitoring started · screening: ' + r.last_result, r.alert ? 'error' : 'success');
    } catch (err) {
      button.disabled = err.status === 409;
      button.textContent = err.status === 409 ? 'Already monitored' : 'Monitor this wallet';
      if (err.status !== 409) notify(err.message, 'error');
    }
  }

  const ruleLabels = new Map([
    ['NOT_REQUESTED', 'Not requested'], ['NO_ACTIVE_RULES', 'No active rules'],
    ['UNAVAILABLE', 'History unavailable'], ['MATCHED', 'Rule matches found'],
    ['EMPTY_PAGE', 'No transfers on the retrieved page'],
    ['NO_HITS_ON_PAGE', 'No rule hits on the retrieved page'],
  ]);

  function ruleOutcome(result) {
    return result.rule_hits?.length ? 'Rule matches found' : ruleLabels.get(result.rule_status) || 'Assessment unavailable';
  }

  function ruleSummary(result) {
    return `<p class="hint"><b>Organisation transfer rules:</b> ${ruleOutcome(result)}</p>`;
  }

  const historyLabels = new Map([
    ['NOT_REQUESTED', 'Not requested'], ['UNAVAILABLE', 'Unavailable'],
    ['PARTIAL', 'Partial history'], ['CONFLICTING_METADATA', 'Conflicting coverage metadata'],
    ['PROVIDER_REPORTED_COMPLETE', 'Provider reports complete history'],
    ['UNVERIFIED', 'Coverage unverified'],
  ]);

  function historyCells(history) {
    const label = historyLabels.get(history?.status) || 'Coverage unverified';
    if (!history || ['NOT_REQUESTED', 'UNAVAILABLE'].includes(history.status)) return [label, '', '', ''];
    const time = history.retrieved_at;
    return [label, history.source, typeof time === 'string' && Number.isFinite(Date.parse(time)) ? time : '',
      Number.isSafeInteger(history.transfer_count) && history.transfer_count >= 0 ? history.transfer_count : ''];
  }

  function historyEvidence(history) {
    const [label, source, time, count] = historyCells(history);
    const details = source || time || count !== ''
      ? ` · Source: ${e(source || 'unknown')} · Retrieved: ${time ? e(fmtTime(time)) : 'unknown'} · Transfers on page: ${e(count === '' ? 'unknown' : count)}`
      : '';
    return `<p class="hint"><b>Exposure history:</b> ${label}${details}</p>`;
  }

  // S7.21.01: where the sampled funds came from and went to, by counterparty category (one category per transfer)
  function sourceUse(r) {
    const b = r.source_use;
    if (!b) return '<p class="hint"><b>Source and use of funds:</b> not available, because this screening did not read the address\'s transactions.</p>';
    const rows = [];
    for (const [side, label] of [['source_of_funds', 'Source (incoming)'], ['use_of_funds', 'Use (outgoing)']]) {
      for (const [asset, s] of Object.entries(b[side] || {})) {
        const cats = Object.entries(s.by_category || {}).sort((x, y) => y[1].value - x[1].value)
          .map(([c, v]) => `${e(c)} ${v.share_pct == null ? '—' : e(v.share_pct) + '%'} (${e(v.transfers)})`).join(' · ');
        rows.push([e(label), e(asset), `${e(s.total)} <span class="hint">(${e(s.transfers)} transfers)</span>`, cats,
          s.unknown_share_pct == null ? '—' : e(s.unknown_share_pct) + '%']);
      }
    }
    if (!rows.length) return '<p class="hint"><b>Source and use of funds:</b> no transfers with a counterparty in the transactions read.</p>';
    const period = Array.isArray(b.period) ? ` · ${e(fmtTime(b.period[0]))} to ${e(fmtTime(b.period[1]))}` : '';
    return '<p><b>Source and use of funds (transactions read only):</b></p>' +
      table(['Direction', 'Asset', 'Denominator', 'Share by counterparty category', 'Unknown'], rows) +
      `<p class="hint">${e(b.note)} · ${e(b.methodology)}${period}</p>`;
  }

  function render(d) {
    const net = d.network, check = globalThis.screeningCheck || {chip: () => '', html: () => ''};
    const counts = Object.entries(d.counts).filter(([, n]) => n).map(([k, n]) => screeningBadge(k, n)).join(' ');
    $('scResult').innerHTML = `<p>${counts || 'No valid addresses.'}</p>` +
      (d.invalid.length ? `<div class="message error">${d.invalid.map(i => `${e(i.address)}: ${e(i.reason)}`).join('<br>')}</div>` : '') +
      d.results.map(r => `<details class="ind ${r.status_rank <= 3 ? 'on' : ''}"${d.results.length === 1 ? ' open' : ''}><summary>${addrLink(net, r.address, r.address)} ${check.chip(r.check)} ${screeningBadge(r.status)} ${freshnessIndicator(r.sanctions)}</summary>` +
        `<p><b>Why:</b> ${e(r.reasons.join(' '))}</p>` + check.html(r, h => txLink(net, h)) + (r.check ? '<details class="sck-side"><summary><b>All evidence</b></summary>' : '') +
        sanctionsEvidence(r.address, r.sanctions) +
        sanctionsSyncStatus(r.sanctions && r.sanctions.sync_status) +
        (r.labels.length ? '<p><b>Labels (with source reliability):</b></p>' + table(['Label', 'Category', 'Classification', 'Source', 'Reviewed'], r.labels.map(l => [e(l.label), e(l.category), e(l.classification),
          sourceLink(l.source, l.source_url), e(fmtTime(l.last_reviewed))])) : '<p class="hint">No labels for this address.</p>') +
        ruleSummary(r) + historyEvidence(r.history_evidence) + sourceUse(r) +
        (r.direct_exposure.length ? '<p><b>Direct exposure:</b></p>' + table(['Counterparty', 'Sanctions', 'Labels', 'Transactions'], r.direct_exposure.map(x => [addrLink(net, x.address), e(x.sanctions),
          e(x.labels.map(l => l.label).join(', ') || '—'), x.transactions.map(h => txLink(net, h)).join(', ')])) : '') +
        (r.indirect_exposure.length ? '<p><b>Indirect exposure:</b></p>' + table(['Address', 'Hop', 'Path'], r.indirect_exposure.map(x => [addrLink(net, x.address), e(x.hop), e((x.path || []).map(short).join(' → '))])) : '') +
        (r.organisation_list ? `<p><b>Organisation list:</b> <span class="badge ${r.organisation_list.list === 'blacklist' ? 'b-bad' : 'b-ok'}">${e(r.organisation_list.list)}</span> ${e(r.organisation_list.reason || '')} <span class="hint">(your organisation's decision, added by ${e(r.organisation_list.added_by)})</span></p>` : '') +
        ((r.rule_hits || []).length ? '<p><b>Your risk rules matched:</b></p>' + table(['Rule', 'Severity', 'Counterparty', 'Amount', 'Transactions'], r.rule_hits.map(h => [e(h.rule), `<span class="badge ${h.severity === 'critical' || h.severity === 'high' ? 'b-bad' : 'b-warn'}">${e(h.severity)}</span>`, `${e(h.direction)} ${addrLink(net, h.counterparty)}<br><span class="hint">${e(h.categories.join(', '))}</span>`, `${e(h.amount)} ${e(h.asset)}`, h.transactions.map(x => txLink(net, x)).join(', ')])) : '') +
        ((r.blacklist_interactions || []).length ? '<p><b>Interactions with your blacklist:</b></p>' + table(['Counterparty', 'Reason', 'Transactions'], r.blacklist_interactions.map(x => [addrLink(net, x.address), e(x.reason || '—'), x.transactions.map(h => txLink(net, h)).join(', ')])) : '') +
        (r.data_gaps.length ? `<p class="hint"><b>Data gaps:</b> ${e(r.data_gaps.join(' '))}</p>` : '') +
        (r.check ? '</details>' : '') + `<p class="hint">Screened ${e(fmtTime(r.freshness.screened_at))}${r.entered_address && r.entered_address !== r.address ? '. Entered as ' + e(r.entered_address) : ''}</p>` + monitorButton(net, r.address) + `</details>`).join('') +
      `<p class="hint">${e(d.note)} ${e(d.indirect_note || '')} · ${e(d.methodology_version)}</p>`;
  }

  function csv() {
    const rows = [['network', 'address', 'status', 'reasons', 'sanctions', 'labels', 'direct_exposure', 'data_gaps', 'screened_at',
      ...snapshotColumns, ...syncColumns, 'history_coverage', 'history_source', 'history_retrieved_at', 'history_transfer_count', 'transfer_rule_outcome',
      'risk_score', 'risk_band', 'known_as', 'counterparties_known_pct', 'exposure']]
      .concat(last.results.map(r => [r.network, r.address, r.status, r.reasons.join(' '), r.sanctions.classification,
        r.labels.map(l => `${l.label} [${l.classification}; ${l.source}]`).join(' | '), r.direct_exposure.map(x => x.address).join(' '),
        r.data_gaps.join(' '), r.freshness.screened_at, ...snapshotCells(r.sanctions), ...syncCells(r.sanctions), ...historyCells(r.history_evidence), ruleOutcome(r),
        r.check?.score ?? '', r.check?.band ?? '', r.check?.entity.name ?? '', r.check?.exposure.identified_pct ?? '', (r.check?.exposure.all || []).map(x => `${x.title} ${x.share_pct === null ? 'no price' : x.share_pct + '%'}`).join(' | ')]));
    download(`amlpro-screening-${last.network}.csv`, rows.map(r => r.map(csvCell).join(',')).join('\n'), 'text/csv');
  }

  function transactionCsv() {
    if (!lastTx) return;
    const rows = [['network', 'tx_hash', 'address', 'status', 'reasons', 'sanctions', 'labels', 'data_gaps', 'screened_at',
      ...snapshotColumns, 'transaction_source', 'transaction_source_url', ...syncColumns, 'transfer_rule_outcome']]
      .concat(lastTx.results.map(r => [r.network, lastTx.tx_hash, r.address, r.status, r.reasons.join(' '),
        r.sanctions.classification, r.labels.map(l => l.label + ' [' + l.classification + '; ' + l.source + ']').join(' | '),
        (r.data_gaps || []).join(' '), r.freshness.screened_at, ...snapshotCells(r.sanctions),
        lastTx.transaction?.source, lastTx.transaction?.source_url, ...syncCells(r.sanctions), ruleOutcome(r)]));
    download('amlpro-transaction-screening-' + lastTx.network + '.csv',
      rows.map(row => row.map(csvCell).join(',')).join('\n'), 'text/csv');
  }

  // S7.21.02: the transaction-level result is the most serious participant result, decided by the server.
  function overallHtml(d) {
    const reasons = Array.isArray(d.overall.reasons) ? d.overall.reasons : [];
    return '<p><b>Transaction result:</b> ' + screeningBadge(d.overall.status) + '</p>' +
      (reasons.length ? '<p class="hint">' + e(reasons.join(' ')) + '</p>' : '') +
      (d.scope ? '<p class="hint"><b>Scope:</b> ' + e(d.scope) + '</p>' : '');
  }

  function earlierHtml(history, currentId) {
    if (!history || !Array.isArray(history.items)) {
      return '<p class="hint">Earlier screenings of this transaction could not be loaded.</p>';
    }
    const earlier = history.items.filter(item => item && item.id !== currentId).slice(0, 5);
    if (!earlier.length) return '<p class="hint">This is your first saved screening of this transaction.</p>';
    return '<p><b>Your earlier screenings of this transaction</b></p><ul>' + earlier.map(item =>
      '<li>' + e(fmtTime(item.screened_at)) + ' · ' + screeningBadge(item.status) +
      (item.participants_truncated ? ' · <span class="badge b-warn">Participant cap reached</span>' : '') +
      ' · OFAC snapshot ' + e(item.sanctions_snapshot_id || 'unavailable') + '</li>').join('') + '</ul>' +
      (history.truncated ? '<p class="hint">Only the most recent screenings are listed.</p>' : '') +
      '<p class="hint">' + e(history.note || '') + '</p>';
  }

  async function goTransaction(ev) {
    ev.preventDefault();
    const network = $('scTxNet').value, txHash = $('scTxHash').value.trim();
    const button = $('scTxGo'); button.disabled = true; button.textContent = 'Screening…';
    lastTx = null; $('scTxCsv').classList.add('hidden');
    $('scTxResult').innerHTML = '<p class="hint">Retrieving transaction and screening participants…</p>';
    try {
      const d = await api('/api/v1/intel/screen/transaction', {
        method: 'POST', body: JSON.stringify({network, tx_hash: txHash, purpose: $('scTxPurpose')?.value || 'general'})
      });
      lastTx = d; $('scTxCsv').classList.remove('hidden');
      const counts = Object.entries(d.counts).filter(([, n]) => n)
        .map(([k, n]) => screeningBadge(k, n)).join(' ');
      const txMeta = [d.transaction.status, d.transaction.block != null ? 'Block ' + d.transaction.block : '',
        d.transaction.timestamp ? fmtTime(d.transaction.timestamp) : '',
        d.transaction.fee != null ? 'Fee ' + d.transaction.fee + ' ' + (d.transaction.fee_asset || '') : ''].filter(Boolean).join(' · ');
      const txSource = sourceLink(d.transaction.source || (d.transaction.source_url ? 'Transaction source' : 'Source unavailable'),
        d.transaction.source_url);
      $('scTxResult').innerHTML = '<p>' + txLink(network, d.tx_hash) + ' · ' + d.addresses_screened +
        ' participants screened' + (d.addresses_truncated ? ' · <span class="badge b-warn">Participant cap reached</span>' : '') + '</p>' +
        '<p class="hint">' + e(txMeta) + ' · ' + txSource + '</p>' + (d.executed === false ? '<p class="message error">This transaction failed. Nothing moved; the addresses are only named in it.</p>' : '') +
        '<p>' + (counts || 'No screening results') + '</p>' +
        (d.results.length ? table(['Address', 'Role in the transaction', 'Screening result', 'Reason', 'Sanctions source and freshness'], d.results.map(r => [
          addrLink(network, r.address, r.address), e((r.roles || []).join(', ') || 'not known'), screeningBadge(r.status) + ruleSummary(r),
          e(r.reasons.concat(r.data_gaps || []).join(' ')), freshnessIndicator(r.sanctions) + sanctionsSyncStatus(r.sanctions && r.sanctions.sync_status)
        ])) : '') +
        (d.invalid_addresses.length ? '<p class="hint">Skipped invalid participant addresses: ' +
          e(d.invalid_addresses.map(x => x.address).join(', ')) + '</p>' : '') +
        '<p class="hint">' + e(d.note) + '</p>';
      if (d.overall) $('scTxResult').insertAdjacentHTML('afterbegin', overallHtml(d));
      if (d.check && globalThis.screeningCheck) $('scTxResult').insertAdjacentHTML('afterbegin', globalThis.screeningCheck.transaction(d.check, d.saved && d.saved.id, network, d.tx_hash));
      if (d.saved && d.saved.status !== 'saved') {
        $('scTxResult').insertAdjacentHTML('afterbegin', '<div class="message error">' +
          e(d.saved.warning || 'This screening could not be saved to your screening history.') + '</div>');
      } else if (d.saved) {
        globalThis.screeningQueue?.refresh();
        let earlier = null;
        try {
          earlier = await api('/api/v1/intel/screen/transaction/history?network=' + encodeURIComponent(network) +
            '&tx_hash=' + encodeURIComponent(d.tx_hash) + '&limit=6');
        } catch { /* The screening is shown; only the earlier list is missing. */ }
        $('scTxResult').insertAdjacentHTML('beforeend', earlierHtml(earlier, d.saved.id));
        $('scTxResult').insertAdjacentHTML('beforeend', '<div id="scTxCase" class="mt"></div>');
        globalThis.screeningCase?.mount($('scTxCase'), {kind: 'transaction', screening_id: d.saved.id,
          title: 'Add this saved transaction screening to a case'});
      }
    } catch (err) { $('scTxResult').innerHTML = '<div class="message error">' + e(err.message) + '</div>'; }
    finally { button.disabled = false; button.textContent = 'Screen transaction'; }
  }

  const BATCH = 25, MAX_LIST = 200; // BATCH is the server's limit for one request.

  function merge(total, part) {
    if (!total) return part;
    const counts = {...total.counts};
    for (const [k, n] of Object.entries(part.counts)) counts[k] = (counts[k] || 0) + n;
    return {...part, counts, results: total.results.concat(part.results), invalid: total.invalid.concat(part.invalid),
      queue: total.queue && total.queue.status !== 'saved' ? total.queue : part.queue};
  }

  async function go(ev) {
    ev.preventDefault();
    last = null; $('scCsv').classList.add('hidden');
    const addresses = [...new Set($('scAddrs').value.split(/[\s,;]+/).map(x => x.trim()).filter(Boolean))];
    const network = $('scNet').value, exposure = $('scExposure').checked;
    if (addresses.length > MAX_LIST) {
      $('scResult').innerHTML = `<div class="message error">Screen up to ${MAX_LIST} addresses at a time. This list has ${addresses.length}. Nothing was screened.</div>`;
      return;
    }
    const b = $('scGo'); b.disabled = true; b.textContent = 'Screening…';
    let done = 0, merged = null, failure = null;
    try {
      while (done < addresses.length) {
        if (addresses.length > BATCH) b.textContent = `Screening ${done + 1}–${Math.min(done + BATCH, addresses.length)} of ${addresses.length}…`;
        merged = merge(merged, await api('/api/v1/intel/screen', {method: 'POST', body: JSON.stringify({network, addresses: addresses.slice(done, done + BATCH),
          check_exposure: exposure, include_indirect: $('scIndirect').checked && addresses.length === 1, purpose: $('scPurpose')?.value || 'general'})}));
        done += BATCH;
      }
    } catch (err) { failure = err; }
    try {
      if (!merged) { $('scResult').innerHTML = `<div class="message error">${e(failure ? failure.message : 'Add at least one address.')}</div>`; return; }
      render(merged);
      last = merged; $('scCsv').classList.remove('hidden');
      if (last.queue && last.queue.status !== 'saved') $('scResult').insertAdjacentHTML('afterbegin', `<div class="message error">${e(last.queue.warning || 'Some results could not be saved to your screening queue.')}</div>`);
      if (failure) {
        const left = addresses.slice(done);
        $('scAddrs').value = left.join('\n');
        $('scResult').insertAdjacentHTML('afterbegin', `<div class="message error"><b>Stopped after ${done} of ${addresses.length} addresses.</b> ${e(failure.message)} ` +
          `The ${left.length} not screened ${left.length === 1 ? 'is' : 'are'} still in the list above.</div>`);
      }
      globalThis.screeningQueue?.refresh();
    } catch (err) { $('scResult').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { b.disabled = false; b.textContent = 'Screen'; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('scForm').addEventListener('submit', go);
    $('scTxForm').addEventListener('submit', goTransaction);
    $('scTxCsv').addEventListener('click', transactionCsv);
    $('scCsv').addEventListener('click', () => last && csv());
    $('scResult').addEventListener('click', ev => { const b = ev.target.closest('[data-sc-watch]'); if (b) startMonitoring(b); });
    const onPage = () => {
      if ((location.hash || '').slice(1) === 'screen') {
        if (!$('scNet').options.length) fillNetworkSelect('scNet', false);
        if (!$('scTxNet').options.length) fillNetworkSelect('scTxNet', false);
      }
    };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof NETS !== 'undefined' && NETS.length) { clearInterval(wait); onPage(); } }, 500);
  });
})();
