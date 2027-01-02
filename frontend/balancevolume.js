// AMLPro: "Balance and volume" card on the Wallet intelligence page (S2.15.04). All amounts and totals come from the server.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  // The price source is named and linked wherever a price is shown (credit promised to DefiLlama, 2027-01-01).
  const priceSource = s => s && typeof s === 'object' ? (/^https:\/\//i.test(String(s.website || s.url || '')) ? `<a href="${e(s.website || s.url)}" target="_blank" rel="noopener noreferrer">${e(s.name)}</a>` : e(s.name)) : e(s || 'unknown');
  const id = i => document.getElementById(i);
  const usd = v => v == null ? null : '$' + String(v).replace(/\B(?=(\d{3})+(?!\d))(?=[^.]*(\.|$))/g, ',');
  const when = t => t ? String(t).replace('T', ' ').replace(/(\.\d+)?(Z|\+00:00)$/, ' UTC') : 'time unknown';
  const name = r => `<span style="display:inline-block;max-width:11em;overflow-wrap:anywhere">${e(r.asset)}${r.token_id != null && r.token_id !== '' ? ' #' + e(String(r.token_id)) : ''}</span>` + (r.contract ? `<br><span class="hint mono" title="${e(r.contract)}">${e(short(r.contract))}</span>` : '');
  let shown = null, request = 0;

  function volumeExclusionsHtml(v) {
    const omissions = v.volume_exclusions || {};
    const excludedRows = [
      omissions.unsettled && e(omissions.unsettled) + ' unsettled',
      omissions.invalid_amount && e(omissions.invalid_amount) + ' invalid or non-positive amounts',
      omissions.missing_identity && e(omissions.missing_identity) + ' without a complete asset identifier'
    ].filter(Boolean);
    return (excludedRows.length ? ' Excluded from totals: ' + excludedRows.join(', ') + '.' : '');
  }

  function html(d) {
    const v = d.volume, p = d.prices;
    const value = r => r.usd_value == null ? `<span class="hint">not priced: ${e(r.not_priced_reason)}</span>`
      : e(Number(r.usd_value) === 0 && r.amount !== '0' ? 'under $0.01' : usd(r.usd_value)) + (r.price_stale ? ' <span class="badge b-warn">stale price</span>' : '') + `<br><span class="hint">price of ${e(when(r.price_time))}</span>`;
    const total = d.total_usd == null ? 'Total value: not available' : `${d.total_is_partial ? 'Partial total' : 'Total value'}: ${usd(d.total_usd)}`;
    const complete = v.complete_history === true ? 'the whole history' : 'only part of the history, so amounts are not lifetime totals';
    return `<p><b>${e(total)}</b> <span class="hint">Prices: ${priceSource(p.source)}, read ${e(when(p.retrieved_at))}. Balance: ${e(d.balance.source || 'source unknown')}, ${e(when(d.balance.retrieved_at))}.</span></p>` +
      (d.missing.length ? `<p class="hint"><b>Missing:</b> ${e(d.missing.join('; '))}.</p>` : '') +
      (p.error ? `<p class="hint">${e(p.error)}</p>` : '') +
      (d.balance.available ? table(['Asset', 'Held', 'Value now (USD)'], d.assets.map(r => [name(r), e(r.amount ?? 'unknown'), value(r)]))
        : `<div class="message error">Balance unavailable: ${e(d.balance.error)}</div>`) +
      (d.spam.length ? `<details class="mt"><summary>Suspected spam or fake tokens (${d.spam.length + d.spam_omitted}), not valued</summary>` +
        table(['Token', 'Held', 'Why'], d.spam.map(r => [name(r), e(r.amount ?? 'unknown'), e(r.reason)])) + '</details>' : '') +
      `<h3 style="font-size:14px" class="mt">Volume in and out</h3>` +
      (v.available ? `<p class="hint">${v.transfers ? `${e(v.transfers)} transfer(s) from ${e(when(v.first_seen))} to ${e(when(v.last_seen))}` : 'No transfers returned'}; ${complete}.` +
          (v.noise_left_out ? ` ${e(v.noise_left_out)} zero-value, dust or fake-name row(s) left out.` : '') + volumeExclusionsHtml(v) +
          (v.error ? ` ${e(v.error)}` : '') + '</p>' +
          table(['Asset', 'In', 'Out'], v.rows.map(r => [name(r), `${e(r.incoming)}<br><span class="hint">${e(r.in_count)} transfer(s)</span>`, `${e(r.outgoing)}<br><span class="hint">${e(r.out_count)} transfer(s)</span>`])) +
          (v.spam_rows.length || v.rows_omitted ? `<p class="hint">Not shown: ${e(v.spam_rows.length)} suspected spam token(s), ${e(v.rows_omitted)} further asset(s).</p>` : '')
        : `<p class="hint">Volume unavailable: ${e(v.error || 'no history source answered')}</p>`) +
      `<p class="hint">${e(d.note)}</p>`;
  }

  function compareHtml(d) {
    const side = (s, word) => s.check ? `<p class="${s.check.state === 'INVALID' ? 'message error' : 'hint'}">${word} snapshot${s.block != null ? ', block ' + e(s.block) : ''}: ${e(s.check.detail)}</p>` : '';
    return (d.invalid ? '<div class="message error"><b>Do not use this comparison.</b> A block of one snapshot was replaced by the network.</div>' : '') + side(d.first, 'Older') + side(d.second, 'Newer') +
      `<p class="hint">From ${e(when(d.first.taken_at))} to ${e(when(d.second.taken_at))}.</p>` +
      table(['Asset', 'Before', 'After', 'Change'], d.rows.map(r => [name(r), e(r.before ?? 'unknown'), e(r.after ?? 'unknown'), e(r.change ?? 'unknown')])) +
      `<p class="hint">${e(d.note)}</p>`;
  }

  async function snapshots(address, mine) {
    const d = await api('/api/v1/workspace/investigations?q=' + encodeURIComponent(address));
    if (mine !== request) return;
    const items = d.items.filter(i => i.title.startsWith('Balance snapshot') && i.address === address && i.network === shown.network);
    const options = pick => items.map((i, n) => `<option value="${e(i.id)}"${n === pick ? ' selected' : ''}>${e(i.title)} (${e(i.id)})</option>`).join('');
    id('bvCompare').innerHTML = items.length < 2 ? (items.length ? '<p class="hint">Save one more snapshot later to see the change.</p>' : '') :
      `<div class="formrow mt"><label class="hint" style="flex:1 1 200px;min-width:0">Older snapshot<br><select class="field" id="bvFirst" style="width:100%">${options(1)}</select></label>` +
      `<label class="hint" style="flex:1 1 200px;min-width:0">Newer snapshot<br><select class="field" id="bvSecond" style="width:100%">${options(0)}</select></label>` +
      '<button class="btn secondary" type="button" id="bvDiff">Compare</button></div><div id="bvDiffOut"></div>';
    if (items.length > 1) id('bvDiff').addEventListener('click', async () => {
      const out = id('bvDiffOut');
      try { out.innerHTML = compareHtml(await api(`/api/v1/intel/balance-volume-compare?first=${encodeURIComponent(id('bvFirst').value)}&second=${encodeURIComponent(id('bvSecond').value)}`)); }
      catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    });
  }

  globalThis.resetBalanceVolume = function () {
    request++; shown = null;
    id('bvOut').innerHTML = '<p class="hint">Press Get balance and volume.</p>';
    id('bvCompare').innerHTML = ''; id('bvSave').classList.add('hidden'); id('bvLoad').disabled = false;
  };

  async function load() {
    if (!W.profile) { notify('Investigate a wallet first', 'error'); return; }
    const net = W.profile.network, addr = W.profile.address;
    globalThis.resetBalanceVolume();
    const mine = request;
    id('bvLoad').disabled = true; id('bvOut').innerHTML = '<div class="message">Reading balance, history and prices…</div>';
    try {
      const d = await api(`/api/v1/intel/balance-volume/${encodeURIComponent(net)}/${encodeURIComponent(addr)}?pages=${id('walletPages').value}`);
      if (mine !== request) return;
      shown = d; id('bvOut').innerHTML = html(d);
      id('bvSave').classList.toggle('hidden', !d.balance.available);
      await snapshots(d.address, mine).catch(() => {});
    } catch (err) { if (mine === request) id('bvOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { if (mine === request) id('bvLoad').disabled = false; }
  }

  async function save() {
    const d = shown, mine = request, b = id('bvSave');
    if (!d) return;
    b.disabled = true;
    try {
      const r = await api('/api/v1/workspace/investigations', {method: 'POST', body: JSON.stringify({
        title: `Balance snapshot ${when(d.generated_at).slice(0, 16)} UTC`, network: d.network, address: d.address, snapshot: d})});
      notify('Saved as ' + r.id, 'success');
      if (mine === request) { b.classList.add('hidden'); await snapshots(d.address, mine); }
    } catch (err) { notify(err.message, 'error'); }
    finally { b.disabled = false; }
  }

  globalThis.volumeExclusionsHtml = volumeExclusionsHtml;
  globalThis.balanceVolumeHtml = html;
  globalThis.balanceCompareHtml = compareHtml;
  document.addEventListener('DOMContentLoaded', () => { id('bvLoad').addEventListener('click', load); id('bvSave').addEventListener('click', save); });
})();
