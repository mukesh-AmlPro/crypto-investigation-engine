# Project Status — AMLPro Crypto Investigator

Last updated: 2026-12-04. Labels: [COMPLETE] tested and verified · [PARTIAL] some implementation · [UNVERIFIED] no live evidence yet · [NOT STARTED].

| # | Master-plan module | Status | Evidence / gap |
|---|---|---|---|
| 1 | Wallet intelligence | [COMPLETE] in code, [UNVERIFIED] live | Balances, tokens, first/last seen, counts, volumes, counterparties, labels, coverage, freshness, filters, pagination, export (tests: `test_intel.py`, `test_chains.py`, browser run) |
| 2 | Transaction investigation | [COMPLETE] in code | Parties, transfers, fees, token movements, contract interaction, sanctions, tx risk, open related wallets |
| 3 | Fund-flow tracing | [COMPLETE] in code | Forward / backward / bidirectional, 1–5 hops, amount/asset/date/counterparty filters, path finding, direct/indirect/historical exposure |
| 4 | Interactive graph | [COMPLETE] in code | Fund flow canvas (MetaSleuth-style: left-to-right flow, per-address transfer picker, expand in/out, drag, undo, filters, notes/colours, save/import/export, PNG) plus Auto trace graph (expand, collapse, path highlight) |
| 5 | Address intelligence | [COMPLETE] | 7 classifications, provenance fields, permissions, CSV/JSON import; no pre-filled database (by design) |
| 6 | Sanctions screening | [COMPLETE] in code, [UNVERIFIED] live download | OFAC SDN ingestion, versioning, add/amend/remove detection, failed updates kept, watchlist re-screen. UN/EU/UK publish no structured addresses |
| 7 | Risk engine | [PARTIAL] | Implemented and explainable; weights are provisional and not yet validated on real cases |
| 8 | Behavioural analytics | [COMPLETE] in code | 9 rule-based indicators with evidence and limitations |
| 9 | Cross-chain investigation | [PARTIAL] | Correlation with mandatory bridge evidence; needs documented bridge labels to be imported |
| 10 | Personal workspace | [COMPLETE] | Saved investigations (integrity hash), notes, graphs, bookmarks, watchlists, re-screening, search |
| 11 | Reports & evidence | [COMPLETE] | PDF with SHA-256 evidence hash, CSV, JSON; encrypted evidence vault |
| 12 | Network centre | [COMPLETE] | 23 networks, live checks, latest block, latency, capability results |
| 13 | Data transparency centre | [COMPLETE] | All sources, terms, coverage, update frequency, status; no fake statistics |
| 14 | AI assistant (optional) | [NOT STARTED] | Optional; core works without paid AI |
| — | Networks | 14/23 LIVE on real verification (2026-12-03); Solana and Bitcoin Cash fixes pending re-check; 7 PARTIAL need free keys or are limited by design | 22 full + Monero limited by design; BNB/Sonic history and Polkadot history need free keys |
| — | Security | [COMPLETE] | MFA, RBAC, tenant isolation, step-up, audit chain, CSRF, hardening |

## Acceptance criteria (Section 21)
Items 1–3, 8–17, 19–20 met in code with automated tests. **Open:** 4–7 (Bitcoin/Ethereum/TRON and token transfers must pass *real* tests — run `py start_amlpro.py verify-networks` and real investigations, record in TEST_RESULTS.md), 18 (external security review). Risk weights need validation before production.
