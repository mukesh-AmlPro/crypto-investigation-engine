// AMLPro: famous public incident examples (roadmap S4.5). One click opens a well-documented attack transaction
// in the Transaction page, so new investigators can learn on real, public cases. Each entry names a public
// post-mortem; the hashes were checked against Etherscan (status, block, time) on 11 Dec 2026.
'use strict';
const INCIDENT_EXAMPLES = [
  {name: 'Bybit cold wallet takeover', date: '21 Feb 2025', loss: '≈ $1.4 billion', network: 'ethereum',
   hash: '0x46deef0f52e3a983b67abf4714448a41dd7ffd6d32d32da69d62081c68ad7882', block: 21895238,
   what: "Signers approved what looked like a routine transfer. It actually replaced the Safe wallet's logic with the attacker's contract. The drain transactions came next.",
   learn: 'Multisig wallets, delegatecall, and why signers must check what they sign.',
   source: 'https://www.certik.com/blog/bybit-incident-technical-analysis', sourceName: 'CertiK'},
  {name: 'Euler Finance flash-loan exploit', date: '13 Mar 2023', loss: '≈ $197 million (in total)', network: 'ethereum',
   hash: '0xc310a0affe2169d1f6feec1c63dbc7f7c62a887fa48795d327d4d2da2d6b111d', block: 16817996,
   what: 'The first DAI drain (about 8.9 million DAI). The attacker borrowed with a flash loan, donated collateral to make its own position insolvent, then liquidated itself at a discount.',
   learn: 'Flash loans, lending protocol logic and multi-step token flows inside one transaction.',
   source: 'https://blocksec.com/blog/euler-finance-incident-the-largest-hack-of-2023', sourceName: 'BlockSec'},
  {name: 'Nomad bridge copy-paste drain', date: '1 Aug 2022', loss: '≈ $190 million (in total)', network: 'ethereum',
   hash: '0xa5fe9d044e4f3e5aa5bc4c0709333cd2190cba0f4e7f16bcf73f49f83e4a5460', block: 15259101,
   what: 'One of the first withdrawals (100 WBTC) after a faulty upgrade let unproven bridge messages through. Hundreds of addresses then copied the call.',
   learn: 'Bridges, many copycat senders, and tracing one drain among many.',
   source: 'https://www.halborn.com/blog/post/the-nomad-bridge-hack-a-deeper-dive', sourceName: 'Halborn'},
  {name: 'Beanstalk governance attack', date: '17 Apr 2022', loss: '≈ $182 million', network: 'ethereum',
   hash: '0xcd314668aaa9bbfebaf1a0bd2b6553d01dd58899c508d4729fa7311dc5d33ad7', block: 14602790,
   what: 'A flash loan bought enough voting power to pass a malicious proposal (BIP-18) at once. The proposal sent the protocol funds to the attacker.',
   learn: 'Governance attacks, flash loans and swaps across many DeFi protocols.',
   source: 'https://www.certik.com/blog/revisiting-beanstalk-farms-exploit', sourceName: 'CertiK'},
];

(function () {
  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s)) : String(s));
  function html() {
    return '<div class="sectionhead"><div><h2>Learn from public incidents</h2><small>Open a well-documented attack transaction. ' +
      'These are public cases; read the linked analysis before drawing conclusions.</small></div></div><div class="examples">' +
      INCIDENT_EXAMPLES.map((x, i) => `<div class="example"><b>${esc(x.name)}</b><div class="hint">${esc(x.date)} · ${esc(x.loss)} · Ethereum block ${esc(x.block)}</div>` +
        `<p>${esc(x.what)}</p><p class="hint">What you learn: ${esc(x.learn)}</p>` +
        `<div class="formrow"><button class="btn secondary" type="button" data-example="${i}">Open this transaction</button>` +
        `<a class="link" href="${esc(x.source)}" target="_blank" rel="noopener noreferrer">Analysis by ${esc(x.sourceName)} ↗</a></div></div>`).join('') + '</div>';
  }
  document.addEventListener('DOMContentLoaded', () => {
    const box = document.getElementById('txExamples');
    if (!box) return;
    box.innerHTML = html();
    box.addEventListener('click', ev => {
      const b = ev.target.closest('[data-example]');
      if (!b) return;
      const x = INCIDENT_EXAMPLES[Number(b.dataset.example)];
      if (x && typeof investigateTx === 'function') investigateTx(x.network, x.hash);
    });
  });
  globalThis.incidentExamples = {list: INCIDENT_EXAMPLES, html};
}());
