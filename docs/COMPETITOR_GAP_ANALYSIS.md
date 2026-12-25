# Competitor capability benchmark

Reviewed 2026-12-09 against public product documentation. The wider list with prices and licences is in [COMPETITOR_REGISTER.md](COMPETITOR_REGISTER.md). The AMLPro column records implementation and review evidence. An open pull request indicates a proposed change. Integration and owner acceptance require separate evidence.

| Offering and documented capability | AMLPro evidence and remaining acceptance criteria |
|---|---|
| **MetaSleuth** offers a fund-flow graph with directional exploration, cross-chain tracing, labels and investigation sharing. [Documentation](https://docs.metasleuth.io/) | M6 has documented graph, path and timeline functionality. Verify bridge transfer correlation and reviewer access with explicit evidence and permission checks. [Bridge evidence](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/230) · [Case review](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/229) |
| **BlockSec** documents blockchain security services, risk screening and monitoring across its products. [Product documentation](https://docs.blocksec.com/) | M8 addresses blockchain address and transaction screening. Verify source freshness, exact matches and disputed-label handling, and disclose source limits. M11 tracks application and evidence governance. [Screening evidence](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/217) · [Sanctions snapshots](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/221) |
| **Phalcon Network** documents an illicit-fund intelligence network and exchange coordination. [Product documentation](https://blocksec.com/phalcon/network) | M8 and M9 have source-linked screening and polling evidence. Independently verify provenance and freshness of any future public incident feed. Access to partner alerts and coordinated interventions requires agreements and is unverified. [Screening](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/217) · [Monitoring](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/220) |
| **Phalcon Explorer** documents execution tracing, contract interaction, state changes and transaction simulation. [Product documentation](https://blocksec.com/phalcon/explorer) | M7 has proposed receipt and block evidence. Verify nested calls and historical state coverage per provider, and distinguish historical records from hypothetical simulation. [Transaction evidence](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/216) · [Block evidence](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/219) · [Provider fallback](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/225) |
| **Phalcon Monitor** is covered by BlockSec’s current Phalcon Security documentation for rule-based detection, alerts and automated response. [Product documentation](https://docs.blocksec.com/phalcon/phalcon-security) | M9 has polling-based alerts. Verify cursor recovery, event deduplication and visible stale-data states. Continuous mempool availability and automated transaction intervention are outside the verified zero-cost scope. [Polling recovery](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/220) |
| **Trace.ai** documents assisted intake, automated tracing and shareable investigation reports. [Product documentation](https://blocksec.com/trace-ai) | M10 uses deterministic analysis. Verify report statements link to evidence and that insufficient data is visible. Conversational intake and autonomous entity identification are unverified. [Trace AI evidence](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/227) |
| **MetaSuites** documents browser tools for fund flows, address labels and token approvals. [Overview](https://docs.blocksec.com/metasuites/overview) · [Approval diagnosis](https://docs.blocksec.com/metasuites/user-security-features/approval-diagnosis) | M10 has in-app tooling and dated evidence of approval review. Verify provider-dependent allowance and operator coverage and document history limits. Browser-extension integration remains unverified. |
| **Safe{Wallet} Monitor** documents monitoring proposals and signatures before execution, risk analysis and notifications. [Product documentation](https://blocksec.com/safe-wallet-monitor) | M9 has a Safe monitoring proposal. Verify proposal status transitions, same-nonce replacements and duplicate suppression. Document Safe API coverage and surface unknown outcomes. Hosted pre-execution verification remains unverified. [Safe monitoring](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/231) · [Safe API](https://docs.safe.global/core-api/api-overview) |

Use the existing milestone and audit registers to track work by ID. A02 owns benchmark maintenance. A05 covers provider contracts, A12 covers bridge corroboration, A15 covers monitoring recovery and A23 covers progress evidence. Test results apply to the recorded commits and capabilities. [Milestone register](AMLPRO_MILESTONES.md) · [Governance review](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/208)

## Historical snapshot · Competitor feature review (2026-12-04)

Historical references: MetaSleuth (BlockSec), GraphSense (AIT / Iknaio, open source), Breadcrumbs, Arkham Intelligence, MistTrack (SlowMist), Chainalysis Reactor. Based on their public documentation, blogs and product pages.

| Capability seen in competitors | AMLPro status |
|---|---|
| Fund-flow canvas, side-panel transfer picker, expand by direction | Done (Fund flow canvas) |
| Start from address or transaction hash | Done |
| Advanced analyze settings (direction, token, time window) | Done (Analyze options) |
| Filters by token, amount, date | Done |
| Automated pathfinding between addresses | Done (PathFinder, up to 4 hops) |
| Chronological storyline | Done (Timeline) |
| Cross-chain tracing in one graph | Done for bridges with documented contract labels |
| Notes, colours, save, export PNG/JSON, reports PDF/CSV/JSON | Done |
| Explainable risk score | Done (provisional methodology) |
| Blockchain-address sanctions screening | Done (exact network-aware matches, source classification, reviewed labels and exposure caveats) |
| Transaction sanctions screening | Done (direct participant addresses from normalized transfers/logs; capped and disclosed; CSV export) |
| EVM token approvals / Permit2 / NFT operator risk | Done (provider-dependent history coverage and explicit partial-window disclosures) |
| Watchlist and re-screening | Done (sanctions re-screen and polling-based activity alerts; not real-time) |
| UTXO address clustering | Implemented as bounded multi-hop co-spend graph exploration (maximum 3 hops / 25 addresses); every edge remains a low-confidence heuristic, not ownership proof; provider coverage and errors are disclosed |
| Very large proprietary label sets (hundreds of millions of addresses) | Not available: AMLPro only uses sourced labels. Candidate: GraphSense public TagPacks (open licence) after licence review |
| Full UTXO entity resolution | Not done: current graph is address-level, page-bounded co-spend exploration; it is not outpoint-exact, does not exhaust history cursors, and must not be treated as ownership proof |
| Real-time monitoring / alerts on new transactions | Not done |
| USD valuation and sort by USD | Not done; needs a permitted price source |
| Collaboration / shared read-only links | Not done; AMLPro is single-owner by design |
| Balance history, NFT holdings | Not done |
| AI narrative (Arkham Ultra-style) | Not done; master prompt Module 14 is optional and must not need a paid API |
