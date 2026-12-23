// One explanatory picture for each product page. Every picture uses the same illustrative case as the homepage: 2.50 ETH leaves a victim
// and ends at a mixer, an exchange and one unresolved branch. Original drawings, no library, no request; the page labels them as not live.
'use strict';
(function (root) {
  const G = '#d9ad5b', T = '#4db6c6', V = '#a99cf0', R = '#f07a86', K = '#8794a7', N = '#5ccf9b', O = '#e0a63a';
  const CASE = [['Victim', 'Drainer', 2.50, '14:02'], ['Drainer', 'Mixer', 0.10, '14:06'], ['Drainer', 'Peel chain', 2.38, '14:09'],
    ['Peel chain', 'Bridge', 1.81, '14:31'], ['Peel chain', 'Unresolved', 0.56, '14:33'], ['Bridge', 'Exchange', 1.80, '15:10']];
  const eth = v => v.toFixed(2) + ' ETH';
  const text = (x, y, s, c = '', a = '') => `<text x="${x}" y="${y}" class="${c}" ${a}>${s}</text>`;
  const svg = (w, h, label, body) => `<div class="pv-scroll" tabindex="0" role="region" aria-label="Illustration, scrollable"><svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${label}">${body}</svg></div>`;

  // Sankey: the band height is the amount, so nothing can be drawn larger than what came in.
  function sankey() {
    const U = 62, X = {Victim: 20, Drainer: 190, Mixer: 380, 'Peel chain': 380, Bridge: 570, Unresolved: 570, Exchange: 760};
    const Y = {Victim: 40, Drainer: 40, Mixer: 20, 'Peel chain': 58, Bridge: 40, Unresolved: 190, Exchange: 40}, C = {Mixer: V, Bridge: T, Unresolved: K, Exchange: N, Victim: '#c9d2de', Drainer: R, 'Peel chain': G};
    const out = {}, inn = {}; let s = '';
    for (const [a, b, v] of CASE) {
      const h = Math.max(3, v * U), y1 = Y[a] + (out[a] || 0), y2 = Y[b] + (inn[b] || 0), x1 = X[a] + 12, x2 = X[b], m = (x1 + x2) / 2;
      out[a] = (out[a] || 0) + h; inn[b] = (inn[b] || 0) + h;
      s += `<path d="M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}V${y2 + h}C${m} ${y2 + h} ${m} ${y1 + h} ${x1} ${y1 + h}Z" fill="${C[b]}" opacity=".32"/>`;
    }
    for (const n of Object.keys(X)) {
      const h = Math.max(out[n] || 0, inn[n] || 0), v = CASE.filter(e => e[1] === n).reduce((t, e) => t + e[2], 0) || CASE[0][2];
      s += `<rect x="${X[n]}" y="${Y[n]}" width="12" height="${h}" rx="2" fill="${C[n]}"/>` + (n === 'Mixer' ? text(X[n] + 20, Y[n] + 3, n, 'b') + text(X[n] + 62, Y[n] + 3, eth(v)) : text(X[n] + 20, Y[n] + h / 2 - 2, n, 'b') + text(X[n] + 20, Y[n] + h / 2 + 16, eth(v)));
    }
    return svg(860, 240, 'Fund flow. 2.50 ETH goes from the victim to the drainer. 0.10 goes to a mixer, 2.38 to a peel chain, then 1.81 to a bridge and 0.56 to an unresolved address. 1.80 reaches an exchange.', s);
  }
  const minutes = t => +t.slice(0, 2) * 60 + +t.slice(3), at = m => 60 + (m - 840) * 8.6;  // 14:00 to 15:25

  function timeline() {
    let s = `<path d="M60 130H800" stroke="#3a4555" stroke-width="2"/>`;
    for (let m = 840; m <= 915; m += 15) s += `<path d="M${at(m)} 125v10" stroke="#5b6779"/>` + text(at(m), 156, `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`, 'm');
    CASE.forEach(([a, b, v, t], i) => {
      const x = at(minutes(t)), up = [34, 100, 66, 34, 72, 50][i], shift = i === 1 ? 6 : 8;
      s += `<path d="M${x} ${up + 4}V130" stroke="${b === 'Unresolved' ? K : G}" ${b === 'Unresolved' ? 'stroke-dasharray="4 4"' : ''}/><circle cx="${x}" cy="130" r="5" fill="${b === 'Unresolved' ? K : G}"/>` + text(x + shift, up + 4, `${a} to ${b}`, 'b h') + text(x + shift, up + 19, `${eth(v)}, ${t} UTC`, 'h');
    });
    return svg(860, 170, 'Timeline of six transfers between 14:02 and 15:10 UTC, each with its amount.', s);
  }

  function donut() {
    const parts = [['Exchange, after the bridge', 1.80, N], ['Unresolved address', 0.56, K], ['Mixer', 0.10, V], ['Fees and small remainders', 0.04, O]], total = 2.50, L = 2 * Math.PI * 70;
    let from = 0, s = '';
    parts.forEach(([n, v, c], i) => {
      const len = v / total * L;
      s += `<circle cx="150" cy="115" r="70" fill="none" stroke="${c}" stroke-width="30" stroke-dasharray="${Math.max(1.5, len - 2)} ${L}" stroke-dashoffset="${-from}" transform="rotate(-90 150 115)"/>`; from += len;
      s += `<rect x="320" y="${38 + i * 42}" width="14" height="14" rx="3" fill="${c}"/>` + text(346, 50 + i * 42, n, 'b') + text(640, 50 + i * 42, eth(v), 'n') + text(720, 50 + i * 42, (v / total * 100).toFixed(1) + '%', 'n');
    });
    return svg(780, 230, 'Where 2.50 ETH ended: 1.80 at an exchange after a bridge, 0.56 unresolved, 0.10 in a mixer and 0.04 in fees and small remainders.', s + text(150, 112, '2.50', 'big') + text(150, 132, 'ETH', 'm'));
  }

  // Alerts arrive at the check after the transfer, never at the moment of the transfer.
  function alerts() {
    let s = text(20, 46, 'Transfers', 'b') + text(20, 106, 'Checks', 'b') + text(20, 166, 'Alerts', 'b'); const X = m => at(m) + 60;
    for (let m = 840; m <= 915; m += 15) s += `<path d="M${X(m)} 82v34" stroke="${T}" stroke-width="3"/>` + text(X(m), 200, `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`, 'm');
    const seen = {};
    for (const [, , , t] of CASE) {
      const m = minutes(t), next = Math.ceil(m / 15) * 15; seen[next] = (seen[next] || 0) + 1;
      s += `<circle cx="${X(m)}" cy="42" r="6" fill="${G}"/><path d="M${X(m)} 50L${X(next)} 80" stroke="#5b6779" stroke-dasharray="3 4"/>`;
    }
    for (const [m, n] of Object.entries(seen)) s += `<path d="M${X(+m)} 118V146" stroke="#5b6779"/><circle cx="${X(+m)}" cy="161" r="14" fill="#2d161b" stroke="${R}" stroke-width="2"/>` + text(X(+m), 166, n, 'm b');
    return svg(880, 215, 'Six transfers, a check every 15 minutes, and alerts grouped at the check that follows each transfer: 3 at 14:15, 2 at 14:45 and 1 at 15:15.', s);
  }

  function waterfall() {
    const F = [['Direct exposure to a listed address', 35, R], ['Funds sent to a mixer', 20, V], ['Peel-chain pattern', 12, O], ['Funds passed on within minutes', 5, K]], x = v => 270 + v * 5.2;
    let s = '', sum = 0;
    [[0, 25, '#4fb98a', 'Low'], [25, 60, '#e6c14f', 'Medium'], [60, 90, '#ee8b4a', 'High'], [90, 100, '#e5505f', 'Critical']].forEach(([a, b, c, n]) => { s += `<rect x="${x(a)}" y="206" width="${x(b) - x(a) - 2}" height="8" fill="${c}"/><path d="M${x(a)} 16V206" stroke="#28313e"/>` + text(x(a), 232, `${n} ${a}+`); });
    F.forEach(([n, v, c], i) => { const y = 24 + i * 36; s += text(20, y + 15, n) + `<rect x="${x(sum)}" y="${y}" width="${v * 5.2}" height="22" rx="3" fill="${c}"/>` + text(x(sum + v) + 8, y + 16, '+' + v, 'b'); sum += v; });
    s += text(20, 184, 'Score', 'b') + `<rect x="${x(0)}" y="169" width="${sum * 5.2}" height="22" rx="3" fill="${G}"/>` + text(x(sum) + 8, 185, `${sum}, High`, 'b');
    return svg(860, 240, 'Risk score 72, High, built from four factors: 35, 20, 12 and 5 points.', s);
  }

  const node = (x, y, w, title, sub, c, dash) => `<rect x="${x}" y="${y}" width="${w}" height="52" rx="10" fill="#1c2430" stroke="${c}" stroke-width="1.6" ${dash ? 'stroke-dasharray="5 5"' : ''}/>` + text(x + 14, y + 22, title, 'b') + text(x + 14, y + 40, sub);
  const line = (d, c, dash) => `<path d="${d}" fill="none" stroke="${c}" stroke-width="1.8" ${dash ? 'stroke-dasharray="5 5"' : ''}/>`;

  function caseGraph() {
    return svg(860, 230, 'A case joins 7 wallets, 6 transfers and 3 evidence files. Findings cite them, a reviewer checks them, and the report carries a SHA-256 hash.',
      line('M200 41C250 41 250 115 300 115M200 115H300M200 189C250 189 250 115 300 115', '#5b6779') + line('M470 115H560M690 115H730', G) +
      node(20, 15, 180, '7 wallets', 'with their labels', G) + node(20, 89, 180, '6 transfers', 'each with its hash', G) + node(20, 163, 180, '3 evidence files', 'encrypted, hashed', G) +
      node(300, 89, 170, 'Findings', 'cite wallets and files', T) + node(530, 89, 160, 'Second review', 'open points listed', V) + node(720, 89, 125, 'Report', 'SHA-256', N));
  }

  function lead() {
    const step = (k, t, d) => `<li><span>${k}</span><b>${t}</b><p>${d}</p></li>`;
    return `<ol class="pv-lead">${step('Observed', 'Most of the funds passed on', '2.38 ETH in, 1.81 and 0.56 out within 24 minutes. The transactions are listed.')}${step('Lead', 'Possible peel chain', 'Medium confidence, because one branch could not be read.')}${step('Not proven', 'Who controls the addresses', 'A payment service can show the same pattern.')}${step('Next check', 'Read the unresolved branch', 'Try a second source, then record the result in the case.')}</ol>`;
  }

  function entityMap() {
    return svg(860, 230, 'A website in the centre. Its registration record and archived page are sourced. The wallet is a possible link until reviewed. No company register entry was found.',
      line('M250 45C300 45 300 115 340 115M250 185C300 185 300 115 340 115', T) + line('M530 115C570 115 570 45 610 45', G, true) + line('M530 115C570 115 570 185 610 185', K, true) +
      node(20, 19, 230, 'Registration record', '6 days before first payment', T) + node(20, 159, 230, 'Archived page', 'shows a payment address', T) + node(340, 89, 190, 'claim-reward.example', 'website under review', '#f4f6fa') +
      node(610, 19, 230, '0x51f0…9b07', 'possible link, needs review', G, true) + node(610, 159, 230, 'Company register', 'no entry found', K, true));
  }

  const ALL = {
    trace: [sankey, 'Band height is the amount. The grey branch is a gap: it is drawn, not guessed.'], explorer: [timeline, 'Each point is one transfer with its time and amount.'],
    defi: [donut, 'Shares of the 2.50 ETH. A mixer deposit is a flag, not a sanctions designation.'], monitor: [alerts, 'Alerts come with the next scheduled check, so they follow a transfer by up to 15 minutes in this example.'],
    risk: [waterfall, 'The factors add up to the score. Missing data would show as "Insufficient data", not as Low.'], cases: [caseGraph, 'Another reviewer can follow each finding back to its evidence.'],
    ai: [lead, 'The assistant proposes leads. The investigator decides.'], osint: [entityMap, 'Solid lines have a source. Dashed lines are not confirmed.']};
  root.amlproProductVisual = key => ALL[key] ? `<figure class="pv">${ALL[key][0]()}<figcaption>${ALL[key][1]} <span>Illustrative example · not live data</span></figcaption></figure>` : '';
  root.amlproProductCase = CASE;
}(typeof window !== 'undefined' ? window : globalThis));
