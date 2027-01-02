// S2.16: display provider-returned page coverage metadata without implying full history.
'use strict';
(function (root) {
  const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);
  const statuses = {
    PARTIAL: 'Partial page',
    PROVIDER_REPORTED_COMPLETE: 'Provider-reported complete page',
    UNVERIFIED: 'Page completeness unverified',
    CONFLICTING_METADATA: 'Conflicting provider metadata'
  };
  const evidence = {
    next_cursor_present: 'Provider returned a continuation cursor',
    next_cursor_malformed: 'Provider continuation-cursor metadata was malformed',
    provider_complete_history_true: 'Provider reported complete_history as true',
    provider_complete_history_false: 'Provider reported complete_history as false'
  };

  function render(coverage) {
    if (!coverage || typeof coverage !== 'object' || Array.isArray(coverage)) {
      return '<section id="wPageCoverage" class="notice" aria-label="History page coverage">' +
        '<b>History page coverage:</b> unavailable. This server response did not include page-level coverage metadata; completeness is unknown.' +
        '<p>This says nothing about full address or blockchain history.</p></section>';
    }
    const supportedSchema = coverage.schema_version === 1;
    const rawStatus = typeof coverage.status === 'string' ? coverage.status : '';
    const conflicting = rawStatus === 'PROVIDER_REPORTED_COMPLETE' &&
      (coverage.provider_complete_history !== true || coverage.next_cursor_present !== false ||
       coverage.next_cursor_state !== 'absent');
    const statusText = !supportedSchema
      ? 'Unsupported or unavailable coverage schema'
      : conflicting ? statuses.CONFLICTING_METADATA
      : Object.hasOwn(statuses, rawStatus) ? statuses[rawStatus] : (rawStatus ? 'Unrecognized status: ' + rawStatus : 'Status unavailable');
    const completeText = typeof coverage.provider_complete_history === 'boolean'
      ? 'Provider complete_history flag: ' + String(coverage.provider_complete_history)
      : 'Provider complete_history flag: unavailable';
    const cursorText = typeof coverage.next_cursor_present === 'boolean'
      ? 'Continuation cursor returned: ' + (coverage.next_cursor_present ? 'yes' : 'no')
      : 'Continuation cursor presence: unavailable';
    const cursorState = ['present', 'absent', 'malformed'].includes(coverage.next_cursor_state)
      ? coverage.next_cursor_state : 'not returned';
    const basis = Array.isArray(coverage.evidence_basis)
      ? coverage.evidence_basis.filter(item => typeof item === 'string').map(item =>
        '<li>' + escape(Object.hasOwn(evidence, item) ? evidence[item] : ('Unrecognized evidence basis: ' + item)) + '</li>').join('')
      : '';
    const warnings = Array.isArray(coverage.warnings)
      ? coverage.warnings.filter(item => typeof item === 'string' && item).map(item => '<li>' + escape(item) + '</li>').join('')
      : '';
    const note = typeof coverage.note === 'string' && coverage.note ? '<p>' + escape(coverage.note) + '</p>' : '';
    return '<section id="wPageCoverage" class="notice" aria-label="History page coverage">' +
      '<b>Most recently fetched address-history page:</b> ' + escape(statusText) + '. ' +
      '<p>' + escape(completeText) + ' · ' + escape(cursorText) + ' · cursor state: ' + escape(cursorState) + '.</p>' +
      (basis ? '<p>Evidence basis:</p><ul>' + basis + '</ul>' : '<p>Evidence basis unavailable.</p>') +
      (warnings ? '<p>Provider metadata warnings:</p><ul>' + warnings + '</ul>' : '') +
      note +
      '<p>This is page-level provider evidence only. It does not establish complete address or blockchain history. No numeric confidence score is produced.</p>' +
      '</section>';
  }

  // Native coins, tokens and payments made inside contracts come from different lists, and each can be cut on its own (S2.16).
  const STATES = {complete: 'Read to its beginning', partial: 'Only a part was read', unsupported: 'Exists, but this source does not list it', absent: 'This network has none of its own', unknown: 'Unknown: the list did not arrive or says nothing'};
  const LISTS = {native: 'The network’s own coin', token: 'Tokens and NFTs', internal: 'Coins moved inside contract calls'};
  function renderLists(lists) {
    if (!lists || typeof lists !== 'object') return '';
    return '<div class="tablewrap"><table><thead><tr><th>List</th><th>What was read</th><th>Rows</th><th>Oldest</th><th>Newest</th></tr></thead><tbody>' + Object.keys(LISTS).filter(k => lists[k]).map(k => {
      const l = lists[k], time = v => !v ? '—' : typeof amlproTime !== 'undefined' && amlproTime ? amlproTime.format(v) : new Date(v).toLocaleString();
      return '<tr><td>' + LISTS[k] + '</td><td>' + escape(STATES[l.state] || STATES.unknown) + (l.from_block ? ', back to block ' + escape(l.from_block) : '') + '</td><td>' + escape(l.rows) + '</td><td>' + escape(time(l.oldest)) + '</td><td>' + escape(time(l.newest)) + '</td></tr>';
    }).join('') + '</tbody></table></div>';
  }

  function attach(container, coverage) {
    if (!container || typeof container.insertAdjacentHTML !== 'function') return;
    const previous = typeof container.querySelector === 'function' && container.querySelector('#wPageCoverage');
    if (previous && typeof previous.remove === 'function') previous.remove();
    container.insertAdjacentHTML('beforeend', render(coverage));
  }

  function attachPage(container, response) {
    attach(container, response && response.coverage_confidence);
  }

  root.AMLProHistoryCoverage = { render, renderLists, attach, attachPage };
})(globalThis);
