// Render provider-reported EVM state changes. Values remain raw hex; no ABI meaning is inferred.
function renderEvmStateDiff(sd, net, esc, addrLink, table, fmtTime) {
  const accounts = sd.accounts || [];
  const slots = accounts.flatMap(account => (account.storage_changes || []).map(change => [
    addrLink(net, account.address),
    '<code>' + esc(change.slot) + '</code>',
    '<code>' + esc(change.before) + '</code>',
    '<code>' + esc(change.after) + '</code>',
    esc(['inserted', 'updated', 'cleared'].includes(change.change) ? change.change : 'unknown')
  ]));
  const limitations = (sd.limitations || []).map(item => '<p class="hint">• ' + esc(item) + '</p>').join('');
  return '<p class="hint">' + esc(sd.state || 'State unavailable') + ' · ' +
    esc(sd.account_count ?? accounts.length) + ' account(s)' +
    (sd.truncated ? ' · response truncated by safety limits' : '') +
    ' · ' + esc(sd.storage_changes_count ?? slots.length) + ' storage change(s)</p>' +
    '<h3 style="font-size:14px;margin-top:14px">Account balance and code changes</h3>' +
    '<div class="tablewrap">' + table(['Address', 'Before', 'After', 'Native change', 'Storage slots changed', 'Notes'],
      accounts.map(account => [addrLink(net, account.address), esc(account.balance_before ?? '—'),
        esc(account.balance_after ?? '—'), esc(account.native_delta ?? '—'), esc(account.storage_slots_changed ?? 0),
        esc([account.created && 'created', account.destroyed && 'destroyed',
          account.code_changed && 'code changed'].filter(Boolean).join(', ') || '—')])) + '</div>' +
    '<h3 style="font-size:14px;margin-top:14px">Changed storage slots (raw 32-byte values)</h3>' +
    (sd.storage_changes_truncated ? '<p class="hint">Storage changes are truncated; provider returned more than the display cap.</p>' : '') +
    '<div class="tablewrap">' + table(['Contract', 'Slot', 'Before (hex)', 'After (hex)', 'Change'],
      slots) + '</div>' +
    '<p class="hint">Source: ' + esc(sd.source || 'Unavailable') + ' · Retrieved: ' +
      esc(fmtTime(sd.retrieved_at)) + '</p>' + limitations;
}
