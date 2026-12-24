// AMLPro: an independent look at one finding of a trace. Fixed rules, no AI and no score (roadmap S9.11.02).
// It reads only what the page already has: the trace, its fund ranges and the check with a second source.
'use strict';
(function () {
  const POOLED = new Set(['exchange', 'custodian', 'mixer', 'bridge', 'defi', 'gambling', 'merchant']);
  const UNSETTLED = new Set(['failed', 'reverted', 'pending', 'unconfirmed']);
  const LONG_DAYS = 30, MAX_TX = 10, PLACES = 36n;
  let current = null;

  // Exact amounts: whole numbers of 10^-36, because a sum of floats would show differences that are not there.
  function units(v) {
    const m = /^(\d+)(?:\.(\d{1,36}))?$/.exec(String(v ?? ''));
    return m ? BigInt(m[1] + (m[2] || '').padEnd(Number(PLACES), '0')) : null;
  }
  function text(n) {
    const s = String(n).padStart(Number(PLACES) + 1, '0'), at = s.length - Number(PLACES);
    return (s.slice(0, at) + '.' + s.slice(at)).replace(/\.?0+$/, '');
  }
  const total = list => list.reduce((sum, e) => sum + (units(e.amount) ?? 0n), 0n);
  const assetOf = e => `${e.asset || '?'}|${e.contract || ''}`;
  const hashes = list => [...new Set(list.map(e => e.tx_hash).filter(Boolean))];
  const cats = n => (n?.labels || []).map(l => l.category);
  // Blocks order transfers better than times, which can run backwards on Bitcoin.
  const order = (a, b) => Number.isInteger(a.block) && Number.isInteger(b.block) ? a.block - b.block
    : a.timestamp && b.timestamp ? Date.parse(a.timestamp) - Date.parse(b.timestamp) : NaN;
  const sorted = list => [...list].sort((a, b) => order(a, b) || 0);

  function pathTo(t, address) {
    const known = [t.path_to_target, ...(t.exposures || []).map(x => x.path)].find(p => p?.length && p[p.length - 1] === address);
    const walk = (a, b) => {
      const next = new Map();
      (t.edges || []).forEach(e => (next.get(e[a]) || next.set(e[a], []).get(e[a])).push(e[b]));
      const before = new Map([[t.seed, null]]), queue = [t.seed];
      while (queue.length && !before.has(address)) { const x = queue.shift(); for (const y of next.get(x) || []) if (!before.has(y)) { before.set(y, x); queue.push(y); } }
      const path = [];
      for (let x = before.has(address) ? address : null; x != null; x = before.get(x)) path.unshift(x);
      return path;
    };
    const has = (a, b) => (t.edges || []).some(e => e.from === a && e.to === b);
    if (known && known.every((a, i) => !i || has(known[i - 1], a))) return known;
    if (known && known.every((a, i) => !i || has(a, known[i - 1]))) return [...known].reverse();
    const forward = walk('from', 'to');
    return forward.length ? forward : walk('to', 'from').reverse();  // money that ran to the start wallet, in its own direction
  }

  function review(t, address, verified) {
    const supports = [], against = [], missing = [], nodes = new Map((t.nodes || []).map(n => [n.address, n]));
    const add = (list, words, txs = [], wallets = []) => list.push({text: words, transactions: txs.slice(0, MAX_TX), more: Math.max(0, txs.length - MAX_TX), wallets});
    const path = pathTo(t, address), node = nodes.get(address) || {}, start = path[0] === t.seed;
    const out = {address, path, rules: 'finding-review-1', supports, against, missing};
    if (path.length < 2) { add(missing, 'The trace has no path of transfers in one direction between the start wallet and this wallet.', [], [address]); return out; }
    const steps = path.slice(1).map((b, i) => (t.edges || []).filter(e => e.from === path[i] && e.to === b));
    const shared = [...new Set(steps[0].map(assetOf))].filter(a => steps.every(s => s.some(e => assetOf(e) === a)));
    const flows = (t.fund_flow?.assets || []).filter(a => a.destinations);
    const rows = start ? flows.flatMap(a => [...(a.passed || []), ...a.destinations].filter(r => r.address === address).map(r => ({...r, asset: a.asset, contract: a.contract, traced: a.traced}))) : [];
    // The asset with a worked-out range first, then the one with the most transfers.
    const ranged = a => rows.some(r => assetOf(r) === a), count = a => steps.reduce((n, s) => n + s.filter(e => assetOf(e) === a).length, 0);
    const asset = shared.sort((a, b) => ranged(b) - ranged(a) || count(b) - count(a))[0];
    const used = steps.map(s => asset ? s.filter(e => assetOf(e) === asset) : s), all = used.flat(), name = asset?.split('|')[0];

    steps.forEach((s, i) => { if (used[i].length) add(supports, `Step ${i + 1}: ${used[i].length} recorded transfer${used[i].length === 1 ? '' : 's'}${name ? ` of ${name}` : ''} from ${short(path[i])} to ${short(path[i + 1])}.`, hashes(used[i]), [path[i], path[i + 1]]); });
    if (!asset) add(against, 'No single asset runs along the whole path, so the money was changed on the way or these are separate payments.', hashes(all));
    for (let i = 1; i < used.length && asset; i++) {
      const w = path[i], into = sorted(used[i - 1]), after = sorted(used[i]).filter(e => !(order(e, into[0]) < 0));
      if (into.concat(used[i]).some(e => !e.timestamp && !Number.isInteger(e.block))) add(missing, `A transfer at ${short(w)} has no time, so the order cannot be shown.`, hashes(into.concat(used[i]).filter(e => !e.timestamp)), [w]);
      if (!after.length) { add(against, `Every ${name} payment from ${short(w)} to the next wallet is older than the money that arrived. That money cannot have made this step.`, hashes(into.concat(used[i])), [w]); continue; }
      add(supports, `At ${short(w)} money left after the first traced arrival.`, hashes([into[0], after[after.length - 1]]), [w]);
      const came = total(into), went = total(after);
      if (into.concat(after).every(e => units(e.amount) != null)) {
        if (went > came) add(against, `${short(w)} sent on ${text(went)} ${name}, more than the ${text(came)} that arrived on this path. At least ${text(went - came)} did not come by this path.`, hashes(into.concat(after)), [w]);
        else if (went < came) add(against, `${short(w)} sent on ${text(went)} of the ${text(came)} ${name} that arrived on this path. The rest went elsewhere or stayed.`, hashes(into.concat(after)), [w]);
        else add(supports, `${short(w)} sent on exactly the ${text(came)} ${name} that arrived on this path.`, hashes(into.concat(after)), [w]);
      }
      const prior = into.filter(e => order(e, after[0]) <= 0).pop(), days = prior ? (Date.parse(after[0].timestamp) - Date.parse(prior.timestamp)) / 86400000 : NaN;
      if (days >= LONG_DAYS) add(against, `The money rested ${Math.floor(days)} days at ${short(w)} before the next step. The longer it rests, the more likely it is that other money left instead.`, hashes([prior, after[0]]), [w]);
    }
    path.slice(1, -1).forEach(w => {
      const n = nodes.get(w) || {}, services = [...new Set(cats(n).filter(c => POOLED.has(c)))];
      if (services.length) add(against, `The path runs through ${short(w)}, labelled as a shared service (${services.join(', ')}). Money of many customers is pooled there, so the path does not continue through it.`, [], [w]);
      else if (!(n.labels || []).length) add(missing, `${short(w)} has no label. It may be a service that pools the money of many people.`, [], [w]);
      if (n.error || n.history_coverage === 'ERROR') add(missing, `The history of ${short(w)} could not be read in full, because a request failed.`, [], [w]);
      else if (n.history_coverage === 'COMPLETE') add(supports, `The history of ${short(w)} was read in full, as far as the source lists it.`, [], [w]);
      else add(missing, `The history of ${short(w)} was read only in part, or the source does not say how much it has.`, [], [w]);
    });
    if ((node.labels || []).length) add(supports, `The wallet is labelled: ${node.labels.slice(0, 3).map(l => `${l.label} (${l.classification || 'unrated'}${l.source ? `, ${l.source}` : ''})`).join('; ')}.`, [], [address]);
    else add(missing, 'The wallet has no label, so nothing here says who or what it is.', [], [address]);
    if (node.expanded === false && start) add(missing, 'The trace did not open this wallet, so other money in it and later payments are not known.', [], [address]);

    rows.forEach(r => {
      const zero = Object.values(r.rules).filter(v => v === '0').length, gone = Object.values(r.rules).filter(v => v == null).length, what = `${r.asset} (${r.traced} was sent by the start wallet)`;
      if (r.kind === 'kept') return;  // what stayed says nothing about whether money arrived
      if (r.at_least !== '0') add(supports, `At least ${r.at_least} ${what} must have reached it, however the transfers are read.`, r.transactions);
      else add(against, `All the ${r.asset} that reached it can be other money: the least amount is 0, the most is ${r.at_most}.`, r.transactions, r.mixed_in);
      if (zero) add(against, `${zero} of the 3 accounting rules put${zero === 1 ? 's' : ''} no traced ${r.asset} here.`, r.transactions);
      if (gone) add(missing, `${gone} of the 3 accounting rules cannot be given for ${r.asset}, because a wallet on the way was not read in full.`, [], [...new Set(Object.values(r.not_given_because).flat())].filter(w => !w.startsWith('tx:')));
    });
    if (!rows.length) add(missing, start && t.fund_flow?.available ? 'No range of the money was worked out for this wallet alone.' : 'No range of the money was worked out, because it needs a new trace that follows money out of the start wallet.');

    const odd = all.filter(e => e.flags?.length), open = all.filter(e => UNSETTLED.has(String(e.status || '').toLowerCase()));
    if (odd.length) add(against, 'A transfer on the path looks like spam or a fake token.', hashes(odd));
    if (open.length) add(against, 'A transfer on the path failed or is not confirmed yet.', hashes(open));
    if (all.some(e => !e.tx_hash)) add(missing, 'A transfer on the path has no transaction hash, so it cannot be checked.');
    if (all.some(e => units(e.amount) == null)) add(missing, 'A transfer on the path has no readable amount.', hashes(all.filter(e => units(e.amount) == null)));
    const f = t.filters || {};
    if (f.min_amount || f.date_from || f.date_to || f.excluded?.length) add(missing, 'The trace was filtered by amount, date or wallet, so other transfers between these wallets may be hidden.');

    const key = e => [e.tx_hash, e.from, e.to, e.asset, e.amount].join('|'), states = new Map((verified?.results || []).map(r => [key(r), r.state]));
    const by = wanted => all.filter(e => wanted.includes(states.get(key(e))));
    const same = by(['CONFIRMED']), other = by(['DIFFERENT']), rest = all.filter(e => !['CONFIRMED', 'DIFFERENT'].includes(states.get(key(e))));
    if (same.length) add(supports, `${same.length} of ${all.length} transfers on the path were confirmed by a second source (${verified.second_source}).`, hashes(same));
    if (other.length) add(against, `A second source (${verified.second_source}) shows ${other.length} transfer${other.length === 1 ? '' : 's'} on the path differently.`, hashes(other));
    if (!verified) add(missing, 'The transfers were not checked with a second source. Use "Check with a second source" above.', hashes(all));
    else if (rest.length) add(missing, verified.status === 'NO_SECOND_SOURCE' ? 'There is no second source for this network, so the transfers rest on one source.' : `${rest.length} of ${all.length} transfers on the path were not confirmed by a second source: not checked, not found or no answer.`, hashes(rest));
    return out;
  }

  const PARTS = [['supports', 'What supports it'], ['against', 'What speaks against it'], ['missing', 'What is missing']];
  function html(r, network) {
    const point = p => `<li style="margin-bottom:8px;overflow-wrap:anywhere">${esc(p.text)}` + (p.transactions.length ? `<br>${p.transactions.map(h => txLink(network, h)).join(' ')}${p.more ? ` and ${esc(p.more)} more` : ''}` : '') + '</li>';
    return `<p>Finding: money moved ${r.path.length > 1 ? r.path.map(a => addrLink(network, a)).join(' → ') : `between the start wallet and ${addrLink(network, r.address)}`}.</p>` +
      PARTS.map(([k, title]) => `<h3 style="font-size:15px;margin:14px 0 6px">${title} (${r[k].length})</h3>` + (r[k].length ? `<ul style="padding-left:20px;margin:0">${r[k].map(point).join('')}</ul>` : `<p class="hint">${k === 'missing' ? 'These rules found nothing missing. Other gaps are possible.' : 'These rules found nothing.'}</p>`)).join('') +
      '<p class="hint">Fixed rules over the records of this trace, with no AI. The number of points is not a score. Nothing here shows who owns a wallet.</p>';
  }

  // The wallets a person is most likely to ask about come first.
  function choices(t) {
    const list = [t.target, ...(t.exposures || []).map(x => x.address), ...(t.nodes || []).filter(n => n.labels?.length).map(n => n.address),
      ...(t.fund_flow?.assets || []).flatMap(a => (a.destinations || []).map(r => r.address)), ...(t.nodes || []).map(n => n.address)];
    const known = new Set((t.nodes || []).map(n => n.address));
    return [...new Set(list)].filter(a => a && a !== t.seed && known.has(a));
  }
  const verified = () => globalThis.traceVerify?.result || null;
  function refresh() {
    const pick = document.getElementById('gReviewPick'), out = document.getElementById('gReview');
    if (pick && out) out.innerHTML = current && pick.value ? html(review(current, pick.value, verified()), current.network) : '';
  }
  function show(t) {
    current = t.edges ? t : null;  // a saved graph has no trace to review
    const pick = document.getElementById('gReviewPick'); if (!pick) return;
    const nodes = new Map((t.nodes || []).map(n => [n.address, n])), list = current ? choices(t) : [];
    pick.innerHTML = `<option value="">${current ? list.length ? 'Choose a wallet' : 'This trace found no other wallet' : 'Run the trace again to review it'}</option>` +
      list.map(a => `<option value="${esc(a)}">${esc(short(a))}${a === t.target ? ' · target' : ''}${nodes.get(a).flagged ? ' · flagged' : ''}${nodes.get(a).labels?.length ? ' · ' + esc(nodes.get(a).labels[0].label) : ''}</option>`).join('');
    refresh();
  }
  function exported() {
    if (!current) return undefined;
    const chosen = document.getElementById('gReviewPick')?.value, listed = [current.target, ...(current.exposures || []).map(x => x.address)].filter(a => a && choices(current).includes(a));
    return [...new Set([...(chosen ? [chosen] : []), ...listed])].slice(0, 10).map(a => review(current, a, verified()));
  }
  function install() {
    const pick = document.getElementById('gReviewPick'); if (!pick) return;
    pick.addEventListener('change', refresh);
    document.addEventListener('click', e => {
      const b = e.target.closest('[data-review]'); if (!b || !current) return;
      pick.value = b.dataset.review;
      if (pick.value !== b.dataset.review) return notify('This wallet is not part of the graph of this trace, so it cannot be reviewed.', 'error');
      refresh(); document.getElementById('gReviewCard').scrollIntoView({block: 'start'}); pick.focus({preventScroll: true});
    });
  }
  globalThis.findingReview = {review, html, show, refresh, exported, pathTo};
  if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', install, {once: true});
})();
