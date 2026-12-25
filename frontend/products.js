// AMLPro public product pages (/products/<name>): what the product does today, how it helps, one real or illustrative view, and its limits.
// Only features that work now are listed. No live data is shown here.
'use strict';
(function () {
  const PRODUCTS = {
    trace: {name: 'AMLPro Trace', app: 'flow', line: 'Follow the movement of digital assets', lead: 'Visualize fund flows and investigate transaction paths across supported blockchains.',
      shot: ['The fund flow canvas with a public Bitcoin address from the 2017 WannaCry attack. Incoming transfers are on the left, outgoing on the right.', 1400, 888],
      caps: [['Fund flow in both directions', 'Follow assets forward to where they went, or backward to where they came from.'], ['Interactive canvas', 'Expand a wallet, open a transfer, add notes and export the graph.'], ['Path to a target', 'Check whether funds from one address reached another.'],
        ['Cross-chain movement', 'Continue an investigation when funds cross a supported bridge.'], ['Wallet relationships', 'See addresses that may be connected, with the reason for each link.'], ['Visible gaps', 'Unread history is marked on the graph, so nobody mistakes it for an ending.']],
      helps: 'Tracing by hand means dozens of browser tabs and a spreadsheet. Trace keeps the whole path on one canvas and saves it to the case.',
      steps: ['Enter an address', 'Choose direction and depth', 'Expand and filter the graph', 'Save it to a case'], uses: ['Stolen funds', 'Investment scams', 'Exchange deposits'],
      faq: [['Does a path prove who controls the addresses?', 'No. It shows how assets moved. Ownership needs other evidence.'], ['How deep can a trace go?', 'You choose the depth. The result states how much history was read.']],
      limits: 'Movement between addresses does not prove common ownership. History depth differs by network.'},
    explorer: {name: 'AMLPro Explorer', app: 'wallet', line: 'Understand wallets, transactions and contracts', lead: 'Understand the activity behind blockchain addresses, transactions and smart contracts.',
      shot: ['Wallet activity, counterparties and active hours of a public Bitcoin address from the 2017 WannaCry attack.', 1400, 802],
      caps: [['Wallet intelligence', 'Balances, activity over time, counterparties and labels in one view.'], ['Transaction forensics', 'Who sent what to whom, in plain language and in full detail.'], ['Balance changes', 'See which address gained or lost each asset.'],
        ['Contract calls and events', 'Decode what a transaction did inside a contract.'], ['Token approvals', 'Find permissions that let someone else move the tokens.'], ['Contract inspection', 'Read the published contract source where it is available.']],
      helps: 'A block explorer shows raw records. AMLPro Explorer adds labels, context and a summary that a colleague can read.',
      steps: ['Enter an address or transaction', 'Read the summary', 'Open the details that matter', 'Add the finding to a case'], uses: ['Incident review', 'Wallet due diligence', 'Phishing approvals'],
      faq: [['Can I look up any wallet?', 'Yes, on the <a href="/coverage">supported networks</a>, within your monthly search limit.'], ['Do I need to connect a wallet?', 'No. AMLPro only reads public data and never asks for keys.']],
      limits: 'Detailed contract analysis is available on selected Ethereum-compatible networks.'},
    defi: {name: 'AMLPro DeFi', app: 'transaction', line: 'Investigate protocol activity', lead: 'Investigate decentralized finance activity and protocol interactions.',
      shot: ['A public Uniswap swap on Ethereum, decoded from its transaction record.', 1400, 766],
      caps: [['Swaps and liquidity', 'See which assets were exchanged and where.'], ['Lending activity', 'Follow deposits, borrowing and liquidations.'], ['Bridge interactions', 'Recognize when funds move to another network.'], ['Mixer interactions', 'Identify deposits to and withdrawals from known mixer contracts.'], ['Protocol identification', 'A protocol is named only when there is evidence for it.']],
      helps: 'One DeFi transaction can hide ten transfers. AMLPro DeFi turns it into a short list of actions an investigator can explain.',
      steps: ['Open a transaction', 'Decode the protocol actions', 'Check the evidence', 'Record the finding'], uses: ['Protocol exploits', 'Laundering through swaps', 'Mixer exposure'],
      faq: [['Is using a mixer a sanctions match?', 'No. It is a flag for review. A sanctions match is shown separately.'], ['Can a mixer deposit be linked to a withdrawal?', 'AMLPro does not claim such links.']],
      limits: 'DeFi decoding covers Ethereum-compatible networks and well-known protocols. Unknown contracts are reported as unknown.'},
    monitor: {name: 'AMLPro Monitor', app: 'watchlist', line: 'Watch addresses and review alerts', lead: 'Monitor blockchain activity and review meaningful changes through configurable alerts.',
      shot: ['A sample watchlist with one officially sanctioned address and one public address from the 2017 WannaCry attack.', 1400, 635],
      caps: [['Watchlists', 'Keep the addresses that matter in one list, alone or as a team.'], ['Configurable alerts', 'Choose amounts, directions, assets and new counterparties.'], ['Multisig monitoring', 'Follow owner changes and pending transactions of Safe wallets.'], ['Team review', 'Assign an alert, discuss it and record the outcome.'], ['Alert to case', 'Open a case from an alert with its details attached.'], ['Notifications', 'Receive alerts in AMLPro, by email or in your team chat.']],
      helps: 'Nobody can refresh fifty wallets a day. Monitor checks them for you and shows only the changes that meet your rules.',
      steps: ['Add an address', 'Set the rules', 'Review the alert', 'Open a case'], uses: ['Stolen fund alerts', 'Customer wallets', 'Treasury multisigs'],
      faq: [['Are alerts instant?', 'No. Addresses are checked at intervals, so an alert follows the transfer.'], ['Can AMLPro block a transfer?', 'No. AMLPro only reads and reports.']],
      limits: 'Monitoring is not in real time, and it never blocks or moves funds.'},
    risk: {name: 'AMLPro Risk & KYT', app: 'screen', line: 'Assess address and transaction risk', lead: 'Assess blockchain address and transaction risk using explainable intelligence.',
      shot: ['Screening two public Bitcoin addresses: one on official sanctions lists, one without a match.', 1400, 806],
      caps: [['Sanctions screening', 'Check addresses against official lists, one at a time or in a batch.'], ['Explainable risk', 'Each score shows the reasons and the evidence behind it.'], ['Counterparty exposure', 'See contact with risky addresses, direct or through other wallets.'], ['Transaction assessment', 'Review a transfer before or after it is accepted.'], ['Your own rules and lists', 'Add policy rules and internal lists for your organization.'], ['Customer profiles', 'Group a customer’s addresses and review them together.']],
      helps: 'A bare score is hard to defend. AMLPro shows why the score was given and says so when there is not enough data.',
      steps: ['Enter addresses', 'Read the result and reasons', 'Record a decision', 'Keep the evidence'], uses: ['Customer onboarding', 'Deposit checks', 'Periodic review'],
      faq: [['Does “no match” mean safe?', 'No. It means that no listed address was found in the data that was checked.'], ['Does AMLPro screen people?', 'No. There is no person, PEP or adverse-media screening. It covers blockchain addresses and transactions.']],
      part: ['kyt', 'Know your transaction (KYT)', 'One page for the checks before and after a transfer. Open it in the workspace under Screening.', [['Address and transaction', 'Check an address or a transaction, with the reasons for the result.'], ['Deposits and withdrawals', 'Check the other side of a customer transfer.'], ['Review queue', 'Work through open results and record who decided what.'], ['Policy and rules', 'Set your own thresholds and review rules.'], ['Report', 'Download a saved result with its evidence references.']]],
      limits: 'Scores support a decision and do not replace one. See the <a href="/dashboard/methodology.html">methodology</a>.'},
    cases: {name: 'AMLPro Cases', app: 'cases', line: 'Organize evidence and report', lead: 'Organize investigations, preserve evidence and prepare reviewable reports.',
      shot: ['The case board with sample cases.', 1400, 565],
      caps: [['Case workspace', 'Wallets, transactions, graphs, notes and tasks in one place.'], ['Evidence preservation', 'Files are encrypted and later changes can be detected.'], ['Timeline and findings', 'Write down what happened and link each statement to its evidence.'], ['Collaboration', 'Share a case with colleagues and ask for a second review.'], ['Reports', 'Export a structured report that can be verified later.'], ['Audit trail', 'A record of who did what, and when.']],
      helps: 'An investigation is only as good as its file. Cases keeps the reasoning and the proof together from the first note to the report.',
      steps: ['Open a case', 'Link wallets and evidence', 'Write findings', 'Export the report'], uses: ['Fraud investigations', 'Internal reviews', 'Referrals to authorities'],
      faq: [['Can someone check a report I send?', 'Yes, with <a href="/verify-report">report verification</a>.'], ['Is a report a regulatory filing?', 'No. It supports an investigation. You decide what to file.']],
      limits: 'AMLPro does not decide whether evidence is admissible in court.'},
    ai: {name: 'AMLPro Assistant', app: 'wallet', line: 'Get evidence-linked leads', lead: 'Work faster with evidence-linked insights and guided analysis.',
      shot: ['Leads for a TRON address that an exchange published in its proof of reserves, each with evidence and other explanations.', 1400, 645],
      caps: [['Investigation leads', 'Patterns worth checking, each with the transactions behind it.'], ['Playbooks', 'Step-by-step guides for common crypto crime cases.'], ['Next steps', 'Suggestions for what to check when evidence is missing.'], ['Plain explanations', 'What a finding means, and what it does not prove.'], ['Case summaries', 'An optional draft written only from the case evidence, with a reference for each sentence.']],
      helps: 'New analysts often ask what to check next. The Assistant answers with evidence, and leaves the decision to them.',
      steps: ['Open a wallet or case', 'Read the leads', 'Check the evidence', 'Write your own conclusion'], uses: ['First review', 'Training', 'Second opinion'],
      faq: [['Is my case sent to an AI provider?', 'No investigation data is sent to an AI provider unless your administrator turns on AI summaries.'], ['Can it change a risk score?', 'No.']],
      limits: 'Leads cover the transactions that were read and can be wrong. An investigator reviews them.'},
    osint: {name: 'AMLPro OSINT', app: 'osint', line: 'Research public records', lead: 'Explore public records and off-chain intelligence alongside blockchain evidence.',
      shot: ['Public registration and DNS records of the reserved domain example.com.', 1400, 742],
      caps: [['Domain intelligence', 'Registration, certificates and archived pages of a website.'], ['Company research', 'Company records and official releases that name an organization.'], ['Scam and threat checks', 'Compare a website with known phishing reports.'], ['Link analysis', 'Connect a website, company and wallet, and review each link.'], ['Domain watch', 'Learn when a watched website changes.']],
      helps: 'A scam wallet usually has a website and a company name in front of it. OSINT brings those records into the same case.',
      steps: ['Enter a website or company', 'Read the records', 'Propose a link', 'Review it and add it to the case'], uses: ['Scam websites', 'Counterparty checks', 'Payment address research'],
      faq: [['Can I search for a private person?', 'No. OSINT covers websites, organizations and projects.'], ['Does a record prove who runs a website?', 'No. It is a lead that needs review.']],
      part: ['entities', 'Companies and other entities', 'What public records say about an organization, each entry with source and date. Private people are not covered.', [['Company profile', 'Register entries, official releases, complaints and news links in one search.'], ['Exchange and protocol directory', 'Names from official and licensed lists. A licence is shown as not known unless somebody has checked the register.'], ['Regulatory references', 'Dated official texts. Allegation, charge, settlement and conviction stay apart.'], ['Entity groups', 'Your own private groups of addresses, with the reason for each one.'], ['Company records of a case', 'Keep what a company says about its own compliance rules, with link and date.']]],
      limits: 'Public records can be missing, old or wrong. Each result shows its source and time.'}
  };
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const key = location.pathname.replace(/\/+$/, '').split('/').pop(), p = PRODUCTS[key];
  document.getElementById('prodNav').innerHTML = Object.entries(PRODUCTS).map(([k, v]) => `<a href="/products/${k}"${k === key ? ' class="on" aria-current="page"' : ''}>${esc(v.name.replace('AMLPro ', ''))}</a>`).join('');
  const main = document.getElementById('prod');
  if (!p) { main.innerHTML = '<h1>Product not found</h1><p class="muted"><a href="/#platform">See all products</a></p>'; return; }
  if (key === 'trace') {  // the 3D demo is large, so its style and code load on this page only
    const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = '/dashboard/ffdemo.css'; document.head.append(css);
    document.getElementById('traceDemo').hidden = false; import('/dashboard/ffloader.js').catch(() => {});
  }
  document.title = `${p.name}: ${p.line}`;
  const picture = window.amlproProductVisual ? window.amlproProductVisual(key) : '';
  const shot = p.shot ? `<figure class="pshot"><img src="/dashboard/shots/tool-${key}.jpg" alt="${esc(p.shot[0])}" width="${p.shot[1]}" height="${p.shot[2]}"><figcaption>${esc(p.shot[0])}</figcaption></figure>` : picture;
  // faq answers and limits may hold links written in this file; nothing here comes from a visitor or an API.
  main.innerHTML = `<section class="pagehead"><h1>${esc(p.name)}</h1><p class="tag2">${esc(p.line)}</p><p class="lead">${esc(p.lead)}</p><div class="ctas"><a class="btn" href="/dashboard/#signup">Request early access</a><a class="btn ghost" href="/dashboard/#${esc(p.app)}">Open in AMLPro</a></div></section>${shot}` +
    `<section><h2>Key capabilities</h2><div class="pcaps">${p.caps.map(c => `<div><h3>${esc(c[0])}</h3><p>${esc(c[1])}</p></div>`).join('')}</div></section>` +
    (p.part ? `<section id="${esc(p.part[0])}"><h2>${esc(p.part[1])}</h2><p>${esc(p.part[2])}</p><div class="pcaps">${p.part[3].map(c => `<div><h3>${esc(c[0])}</h3><p>${esc(c[1])}</p></div>`).join('')}</div></section>` : '') +
    `<section class="phelp"><h2>How it helps</h2><p>${esc(p.helps)}</p><p class="uses">${p.uses.map(u => `<span>${esc(u)}</span>`).join('')}</p></section>` +
    `<section><h2>How it works</h2><ol class="flow5 n4">${p.steps.map(s => `<li><h3>${esc(s)}</h3></li>`).join('')}</ol></section>` +
    (p.shot ? `<section><h2>Example</h2>${picture}</section>` : '') +
    `<section class="faq"><h2>Questions</h2>${p.faq.map(f => `<details><summary>${esc(f[0])}</summary><p>${f[1]}</p></details>`).join('')}</section>` +
    `<p class="note plimits"><b>Good to know.</b> ${p.limits} <a href="/coverage">Supported networks</a> · <a href="/dashboard/limitations.html">Limitations</a></p>`;
}());
