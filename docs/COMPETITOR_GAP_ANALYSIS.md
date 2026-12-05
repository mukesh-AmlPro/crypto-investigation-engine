# Competitor feature review (2026-12-04)

Reviewed: MetaSleuth (BlockSec), GraphSense (AIT / Iknaio, open source), Breadcrumbs, Arkham Intelligence, MistTrack (SlowMist), Chainalysis Reactor. Based on their public documentation, blogs and product pages.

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
