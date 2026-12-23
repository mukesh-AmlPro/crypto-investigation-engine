// AMLPro public product pages (/products/<module>). Content describes what the application does today;
// every capability carries its real status. No live data is shown here.
'use strict';
(function () {
  const A = 'Available', P = 'Limited', N = 'Not yet';
  const PRODUCTS = {
    trace: {name: 'AMLPro Trace', acc: '#f2b544', app: 'flow', tag: 'Fund-flow investigation',
      lead: 'Follow funds forward and backward, hop by hop, on an interactive canvas. Every edge is a real transfer with its transaction, source and time.',
      caps: [[A, 'Forward and backward multi-hop tracing', 'Bounded by hops and addresses, with asset, amount and date filters and exclusions.'],
        [A, 'Interactive fund-flow canvas', 'Expand from any node, select transfers, annotate, save and export the graph (PDF).'],
        [A, 'Where the funds went', 'Labelled destinations of a forward trace by category and entity, with amounts, share of what was sent and the deposit transfers.'],
        [A, 'Path to a target address', 'Highlights the path when the target is reached within the traced hops.'],
        [A, 'Trace completeness', 'Each node states how much of its history was read; gaps are listed, never guessed.'],
        [A, 'Cross-chain hops', 'Bridge legs are linked only with contract evidence on both sides; Hyperlane messages are matched by message ID.'],
        [A, 'Wallet clustering', 'UTXO co-spend clustering, and EVM clustering by shared exchange deposit address and common funder, each with its evidence. Other exchanges\' withdrawal wallets are left out.']],
      steps: ['Paste an address and choose the network.', 'Run a trace with your hop and amount limits.', 'Expand, filter and annotate the graph.', 'Save it to a case and export the evidence.'],
      limits: ['Movement between addresses does not prove who controls them.', 'History depth depends on each network\'s public data source (see Networks).']},
    explorer: {name: 'AMLPro Explorer', acc: '#e3893b', app: 'transaction', tag: 'Transaction forensics',
      lead: 'Open any transaction and see what it actually did: transfers, decoded events, internal calls and who gained or lost each token.',
      caps: [[A, 'Transaction details', 'Status, sender, receiver, value, fee, block and method id.'],
        [A, 'Balance changes', 'Per-address token and native changes computed from the receipt, on any standard RPC.'],
        [A, 'Event decoding', 'Standard token, DeFi and mixer events decoded from the logs.'],
        [A, 'Internal call trace', 'Nested call tree, internal value and revert reasons on Ethereum, Arbitrum, Polygon, Optimism, Base and Avalanche.'],
        [A, 'State diff', 'Exact before-and-after balances and changed storage slots on the same six networks.'],
        [A, 'Simulation', 'Dry-run a call against the latest state and estimate its gas before anything is signed.'],
        [A, 'Call-data decoder', 'Standard selectors computed locally, or an ABI you paste. Unknown selectors are reported as unknown.'],
        [A, 'Token approvals', 'Approval and ApprovalForAll logs with a live allowance re-check (EVM).'],
        [A, 'Contract inspection', 'ABI and verified source where a Blockscout source is configured, with links to public explorers.']],
      steps: ['Paste a transaction hash.', 'Read the transfers and balance changes.', 'Decode DeFi events and trace execution.', 'Add the transaction to a case.'],
      limits: ['Call traces and state diffs are available on the six networks listed; elsewhere the page says so.', 'Rebasing tokens that change balances without Transfer events are not reflected.']},
    defi: {name: 'AMLPro DeFi', acc: '#9b7bff', app: 'transaction', tag: 'Protocol and mixer activity',
      lead: 'Decode swaps, liquidity, lending, liquidations, flash loans, vaults and mixer events, and see why each protocol name was given.',
      caps: [[A, 'Protocol events', 'Uniswap V2/V3/V4, Balancer, Curve, Aave V3 and ERC-4626 vault events.'],
        [A, 'Attribution with evidence', 'Named only for official contracts (sourced lists) or pools whose factory is verified on-chain.'],
        [A, 'Mixer interaction flags', 'Tornado Cash deposits and withdrawals; a flag is not a sanctions designation.'],
        [P, 'Bridge activity', 'Bridge contracts from the label pack; cross-chain matching needs evidence on both sides.'],
        [N, 'MEV and sandwich analysis', 'Planned, as clearly labelled heuristics.']],
      steps: ['Open a transaction on an EVM network.', 'Decode DeFi events.', 'Check the attribution level and its source.', 'Record the finding in a case.'],
      limits: ['An event signature alone never names a protocol.', 'Mixer deposits and withdrawals are not linked to each other.']},
    monitor: {name: 'AMLPro Monitor', acc: '#f5b942', app: 'watchlist', tag: 'Watchlists and alerts',
      lead: 'Watch addresses and Safe multisig wallets on a schedule and get alerts you can turn into cases.',
      caps: [[A, 'Address watchlists', 'Rules for incoming, outgoing and large transfers and new counterparties.'],
        [A, 'Alert hub', 'Severity, owner and status filters, assign to a teammate, comment thread, history and case-from-alert.'],
        [A, 'Alert channels', 'In-app and email, plus Slack, Discord, Telegram and signed webhooks, each with its own severity level.'],
        [A, 'Safe multisig monitoring', 'Owners, threshold, pending and executed transactions, configuration changes.'],
        [P, 'Timing', 'Checks run on a schedule (polling). On BNB Smart Chain, Ethereum, Polygon, Arbitrum, Optimism and Avalanche a free new-block feed can start a check sooner (at most every 5 minutes).']],
      steps: ['Add an address to the watchlist.', 'Choose the alert rules.', 'Review alerts as they arrive.', 'Open a case from an alert.'],
      limits: ['Monitoring is polling-based, so alerts arrive after the next check, not instantly.', 'AMLPro alerts only; it never blocks or moves funds.']},
    risk: {name: 'AMLPro Risk & KYT', acc: '#fa7185', app: 'screen', tag: 'Sanctions and risk intelligence',
      lead: 'Screen blockchain addresses and transactions against official sanctions data, with explainable, sourced risk factors.',
      caps: [[A, 'OFAC address screening', 'Single and batch, with dataset version and freshness.'],
        [A, 'Explainable risk', 'Every factor shows its evidence; methodology is versioned.'],
        [A, 'Labels with sources', 'Each label shows its source and reliability. Official sources include OFAC, FBI-published theft addresses and exchange-published wallets.'],
        [A, 'Customer profiles', 'Group a customer\'s addresses across networks, screen them together and see the most serious result.'],
        [A, 'Custom risk rules', 'Your own rules by counterparty category, direction, minimum amount and asset, with severity; checked on every screening, with templates.'],
        [A, 'Organisation blacklist and whitelist', 'Your own lists; screening flags listed addresses and counterparties. The whitelist never hides a sanctions match.'],
        [A, 'Stablecoin freeze status', 'Tether USDT (Ethereum, TRON) and Circle USDC (Ethereum) freeze status, read from the token contracts.'],
        [P, 'Scam intelligence', 'Public reports stay unverified until reviewed by the Super Admin.']],
      steps: ['Screen an address or a batch.', 'Read the factors and their evidence.', 'Trace exposure if needed.', 'Export the screening evidence.'],
      limits: ['Screening covers blockchain addresses and transactions only. There is no person, PEP or adverse-media screening.', '"No match" never means an address is safe.']},
    cases: {name: 'AMLPro Cases', acc: '#9b7bff', app: 'cases', tag: 'Case management and evidence',
      lead: 'Turn an investigation into documented, auditable work: findings, evidence, graphs and a hashed report.',
      caps: [[A, 'Cases and findings', 'Status, assignment, linked wallets, transactions and saved graphs.'],
        [A, 'Analytics', 'Screening outcomes, searches per day, alerts by severity, time to resolve and cases, with a written summary from the same numbers.'],
        [A, 'Evidence vault', 'Encrypted files with SHA-256 integrity and retention, legal hold supported.'],
        [A, 'Reports', 'PDF, CSV and JSON with a content hash and data-source citations.'],
        [A, 'Audit trail', 'Tamper-evident (hash-chained) log of security and investigation actions.']],
      steps: ['Open a case.', 'Link wallets, transactions and graphs.', 'Add findings and evidence.', 'Generate the hashed report.'],
      limits: ['Anyone can request an account; the Super Admin reviews every request before granting access.', 'A case report supports an investigation; it is not a regulatory filing.']},
    ai: {name: 'AMLPro Assistant', acc: '#3dd598', app: 'wallet', tag: 'Evidence-based investigation leads',
      lead: 'Rule-based findings on a wallet\'s activity, each with its supporting transactions, confidence, data gaps and alternative explanations.',
      caps: [[A, 'Investigation leads', 'Token, dust and phishing checks, payout and peel-chain patterns.'],
        [A, 'Evidence per finding', 'Supporting transactions, confidence basis and what the finding does not prove.'],
        [A, 'Playbooks', 'Step-by-step guides for approval phishing, rug pulls, bridge laundering and more.'],
        [A, 'AI case summary (optional)', 'Off by default. With your own provider key it drafts a summary from the case evidence only, cites every sentence and cannot change scores.']],
      steps: ['Open a wallet.', 'Read the assistant\'s findings and their evidence.', 'Follow the suggested next steps or a playbook.', 'Record your own conclusion.'],
      limits: ['Findings are leads for an investigator, not conclusions.', 'No investigation data is sent to an AI provider unless the Super Admin turns on AI summaries with the organisation\'s own key.', 'They cover the transactions that were retrieved, not necessarily the full history.']},
    osint: {name: 'AMLPro OSINT', acc: '#319aab', app: 'osint', tag: 'Off-chain research',
      lead: 'Research the websites, companies and public records around a wallet, and link them to a case only with a source, a date and a confidence level.',
      caps: [[A, 'Domain and URL research', 'Registration, DNS, certificates and archived snapshots of a website from public sources, each with its retrieval time.'],
        [A, 'Company records', 'Company register entries (GLEIF, Wikidata), US SEC releases that name the company and US CFPB complaint counts.'],
        [A, 'News links', 'Recent headlines from the GDELT Project as links. A headline is a lead to read, not a finding.'],
        [A, 'Phishing domain list', 'A dated community list of crypto phishing domains, checked inside AMLPro. Not listed does not mean safe.'],
        [A, 'Wallet, domain and company links', 'Possible links are recorded with source and confidence, and stay possible until an analyst reviews them.'],
        [P, 'Threat intelligence feeds', 'URLhaus, ThreatFox and Google Safe Browsing answer only where the operator has a free key and the right to use them.'],
        [N, 'Social media and messaging search', 'Planned only for authorised public channels.']],
      steps: ['Enter a website, company or wallet.', 'Read each result with its source and date.', 'Record a possible link and its confidence.', 'Add the reviewed link to a case.'],
      limits: ['There is no search for private individuals, and registrant contact details are not read or stored.', 'Registration and hosting data do not prove who runs a website.']}
  };
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const key = location.pathname.replace(/\/+$/, '').split('/').pop();
  const p = PRODUCTS[key];
  const nav = document.getElementById('prodNav');
  nav.innerHTML = Object.entries(PRODUCTS).map(([k, v]) => `<a href="/products/${k}"${k === key ? ' class="on" aria-current="page"' : ''}>${esc(v.name.replace('AMLPro ', ''))}</a>`).join('');
  nav.insertAdjacentHTML('beforeend', '<a href="/dashboard/public-safety.html" aria-label="Open AMLPro public safety portal">Safety portal</a>');
  const main = document.getElementById('prod');
  if (!p) { main.innerHTML = '<h1>Product not found</h1><p class="muted"><a href="/#modules">See all modules</a></p>'; return; }
  document.title = p.name + ' — AMLPro';
  document.documentElement.style.setProperty('--acc', p.acc);
  const cls = s => s === A ? 'ok' : s === P ? 'part' : 'no';
  main.innerHTML = `<section class="phero"><span class="kicker">${esc(p.tag)}</span><h1>${esc(p.name)}</h1><p class="lead">${esc(p.lead)}</p>` +
    `<div class="ctas"><a class="btn" href="/dashboard/#${esc(p.app)}">Open in the workspace →</a><a class="btn ghost" href="/#tour-section">See it in the product tour</a></div></section>` +
    (window.amlproProductVisual ? window.amlproProductVisual(key) : '') +
    `<section><h2>What it does</h2><div class="caps">${p.caps.map(c => `<div class="cap"><span class="st ${cls(c[0])}">${esc(c[0])}</span><h3>${esc(c[1])}</h3><p>${esc(c[2])}</p></div>`).join('')}</div></section>` +
    `<section><h2>How it works</h2><ol class="steps">${p.steps.map((s, i) => `<li><b>${i + 1}</b><span>${esc(s)}</span></li>`).join('')}</ol></section>` +
    `<section><h2>Limits we state up front</h2><ul class="limits">${p.limits.map(l => `<li>${esc(l)}</li>`).join('')}</ul></section>`;
})();
