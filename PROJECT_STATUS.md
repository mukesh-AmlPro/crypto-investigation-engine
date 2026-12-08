# Project Status — AMLPro Crypto Investigator

Last updated: 2026-12-05. Labels: [COMPLETE] tested and verified · [PARTIAL] some implementation · [UNVERIFIED] no live evidence yet · [NOT STARTED].

| # | Master-plan module | Status | Evidence / gap |
|---|---|---|---|
| 1 | Wallet intelligence | [COMPLETE] in code, [UNVERIFIED] live | Balances, tokens, first/last seen, counts, volumes, counterparties, labels, coverage, freshness, filters, pagination, export (tests: `test_intel.py`, `test_chains.py`, browser run) |
| 2 | Transaction investigation | [COMPLETE] in code, [UNVERIFIED] live | Parties, transfers, fees, ERC-20/ERC-721/ERC-1155 movements, approvals, contract/proxy evidence, DEX/lending events, Balancer V2 liquidity/registry evidence, Hyperlane message IDs, sanctions and explainable tx risk |
| 3 | Fund-flow tracing | [COMPLETE] in code | Forward / backward / bidirectional, 1–5 hops, amount/asset/date/counterparty filters, path finding, direct/indirect/historical exposure |
| 4 | Interactive graph | [COMPLETE] in code | Fund flow canvas (MetaSleuth-style: left-to-right flow, per-address transfer picker, expand in/out, drag, undo, filters, notes/colours, save/import/export, PNG) plus Auto trace graph (expand, collapse, path highlight) |
| 5 | Address intelligence | [COMPLETE] (review workflow + §16 fields added 2026-12-04) | 7 classifications, provenance fields, permissions, CSV/JSON import; no pre-filled database (by design) |
| 6 | Sanctions screening | [COMPLETE] in code, [UNVERIFIED] live download | OFAC SDN ingestion, versioning, add/amend/remove detection, failed updates kept, watchlist re-screen. UN/EU/UK publish no structured addresses |
| 7 | Risk engine | [PARTIAL] | Implemented and explainable; weights are provisional and not yet validated on real cases |
| 8 | Behavioural analytics | [COMPLETE] in code | 9 rule-based indicators with evidence and limitations |
| 9 | Cross-chain investigation | [PARTIAL] | Exact Hyperlane DispatchId/ProcessId matching; only approved OFFICIALLY CONFIRMED or INDEPENDENTLY VERIFIED bridge labels with source URLs qualify. Official Hyperlane and Circle CCTP V2 contract labels are bundled for supported EVM networks; exact correlation is currently Hyperlane-only, and CCTP amount/time candidates remain Medium at most. Other bridge protocols and live bridge-label verification remain gaps |
| — | DeFi protocol intelligence | [COMPLETE] in code, [UNVERIFIED] live | Uniswap V2/V3/V4 swaps and liquidity, Balancer V2 swaps/liquidity/pool registry, Aave/Compound lending/liquidation and ERC-4626 vault events; raw evidence only, no unsupported valuation |
| 10 | Personal workspace | [COMPLETE] | Saved investigations (integrity hash), notes, graphs, bookmarks, watchlists, re-screening, search |
| 11 | Reports & evidence | [COMPLETE] (case report, links, typed findings, decision added 2026-12-04) | PDF with SHA-256 evidence hash, CSV, JSON; encrypted evidence vault |
| 12 | Network centre | [COMPLETE] | 23 networks, live checks, latest block, latency, capability results |
| 13 | Data transparency centre | [COMPLETE] | All sources, terms, coverage, update frequency, status; no fake statistics |
| 14 | AI assistant (optional) | [NOT STARTED] | Optional; core works without paid AI |
| — | Networks | 19/23 LIVE on owner verification (2026-12-04) | Base history needs a paid explorer plan; Bitcoin Cash needs a Blockchair key or Blockbook URL; Polkadot history needs a free Subscan key; Monero limited by design |
| — | Public website (§6) | [COMPLETE] in code | Minimal public site, honest network status, public scam reports with Super Admin review |
| — | Address screening (§15) | [COMPLETE] in code | Six statuses, batch of 25, exact network-aware matching, exposure, provenance. [UNVERIFIED] on live data |
| — | Token approval investigation (§19) | [COMPLETE] in code | ERC-20/NFT/Permit2 approvals, revocation state, current allowance, transferFrom linking. Full history needs a free Etherscan key or Blockscout; RPC fallback = last 50k blocks. [UNVERIFIED] on live data |
| — | Scam network analysis (§23) | [COMPLETE] in code | Multi-victim common destinations with evidence; payout splits. [UNVERIFIED] on live data |
| — | Super Admin control centre (§30) | [COMPLETE] in code | Overview page over existing admin functions; error and backup tracking |
| — | Shared investigations (§29) | [COMPLETE] in code | Frozen read-only copy, expiry, password + lockout, watermark, revoke, audit; no case data |
| — | Monitoring and alerts (§28) | [COMPLETE] in code | Rules, polling job (15 min), alert workflow, case from alert, notification prefs. Polling only, disclosed. [UNVERIFIED] on live data |
| — | Investigation gaps (§22) and playbooks (§24) | [COMPLETE] in code | Gap list on every trace; 10 playbooks with case checklist. [UNVERIFIED] on live data |
| — | Investigation assistant (§20, §21, payout part of §23) | [COMPLETE] in code | 10 rule-based checks with evidence/confidence/alternatives/data gaps. [UNVERIFIED] on live data |
| — | Wallet history download | [COMPLETE] in code | Multi-wallet CSV/XLSX/PDF with filters, preview, coverage flags, backend quotas (Super Admin configurable). [UNVERIFIED] against live sources |
| — | Roles | [COMPLETE] in code | Exactly two roles (Super Admin ×1, Investigator); single Super Admin enforced in the database; automatic migration from old roles; mandatory Super Admin MFA; offline recovery. verified on the owner's real database 2026-12-04 (admin migrated to Super Admin) |
| — | Security | [COMPLETE] | MFA, RBAC, tenant isolation, step-up, audit chain, CSRF, hardening |

## Acceptance criteria (Section 21)
Items 1–3, 8–17, 19–20 met in code with automated tests. **Open:** 4–7 (Bitcoin/Ethereum/TRON and token transfers must pass *real* tests — run `py start_amlpro.py verify-networks` and real investigations, record in TEST_RESULTS.md), 18 (external security review). Risk weights need validation before production.
