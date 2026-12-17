## Current development checkpoint — 2026-12-11

- **S2.5 public Coverage link:** IN PROGRESS on branch `feat/s2-5-public-coverage-link`, based on current main `d27f119b775c91fcb3b9fa1eb323b148b11af347`. Public page now links to the generated capability register; focused UI regression and exact-head CI are pending.
- S2.5 remains TESTING until owner review/merge and authorized production verification show the deployed link and network information.

# Project Status — AMLPro Trace

> **Current status (2026-12-11 onward) lives in [`ROADMAP.md`](ROADMAP.md)**, with section and overall percentages calculated from `docs/roadmap/roadmap.json`. The table below is the 2026-12-05 snapshot, kept for history.

Last updated: 2026-12-05. Labels: [COMPLETE] tested and verified · [PARTIAL] some implementation · [UNVERIFIED] no live evidence yet · [NOT STARTED].

| # | Master-plan module | Status | Evidence / gap |
|---|---|---|---|
| 1 | Wallet intelligence | [COMPLETE] in code, [UNVERIFIED] live | Balances, tokens, first/last seen, counts, volumes, counterparties, labels, coverage, freshness, filters, pagination, export (tests: `test_intel.py`, `test_chains.py`, browser run) |
| 2 | Transaction investigation | [COMPLETE] in code | Parties, transfers, fees, token movements, contract interaction, sanctions, tx risk, open related wallets; bounded provider-dependent EVM callTracer execution trace added in PR #79 |
| 3 | Fund-flow tracing | [COMPLETE] in code | Forward / backward / bidirectional, 1–5 hops, amount/asset/date/counterparty filters, path finding, direct/indirect/historical exposure |
| 4 | Interactive graph | [COMPLETE] in code | Fund flow canvas (MetaSleuth-style: left-to-right flow, per-address transfer picker, expand in/out, drag, undo, filters, notes/colours, save/import/export, PNG) plus Auto trace graph (expand, collapse, path highlight) |
| 5 | Address intelligence | [COMPLETE] (review workflow + §16 fields added 2026-12-04) | 7 classifications, provenance fields, permissions, CSV/JSON import; no pre-filled database (by design) |
| 6 | Sanctions screening | [COMPLETE] in code, [UNVERIFIED] live download | Network-aware OFAC address matching, exact transaction-participant screening, dataset versioning, add/amend/remove detection, failed updates kept, watchlist re-screen, reviewable sourced labels. UN/EU/UK publish no structured addresses |
| 7 | Risk engine | [PARTIAL] | Implemented and explainable; weights are provisional and not yet validated on real cases |
| 8 | Behavioural analytics | [COMPLETE] in code | 9 rule-based indicators with evidence and limitations |
| 9 | Cross-chain investigation | [PARTIAL] | Correlation with mandatory bridge evidence; needs documented bridge labels to be imported |
| 10 | Personal workspace | [COMPLETE] | Saved investigations (integrity hash), notes, graphs, bookmarks, watchlists, re-screening, search |
| 11 | Reports & evidence | [COMPLETE] (case report, links, typed findings, decision added 2026-12-04) | PDF with SHA-256 evidence hash, CSV, JSON; encrypted evidence vault |
| 12 | Network centre | [COMPLETE] | 23 networks, live checks, latest block, latency, capability results |
| 13 | Data transparency centre | [COMPLETE] | All sources, terms, coverage, update frequency, status; no fake statistics |
| 14 | AI assistant (optional) | [NOT STARTED] | Optional; core works without paid AI |
| — | Networks | 16/23 LIVE in the latest public-source CI smoke (2026-12-05); the 19/23 owner run on 2026-12-04 is a separate earlier result | BNB Smart Chain, Polygon, Base and Sonic have native checks but public RPC token-history limits (DEGRADED); Arbitrum and Polkadot history need provider keys (PARTIAL); Monero is partial by design; Base history needs a paid explorer plan; Bitcoin Cash needs a Blockchair key or Blockbook URL; Polkadot history needs a free Subscan key |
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
| — | Security | [COMPLETE] in code | MFA, RBAC, tenant isolation, step-up, audit chain, CSRF, hardening. External security review remains outstanding |

## Production deployment — 2026-12-05

- Railway production service `amlpro-trace-api` is Online with one running replica and no active warning/critical notifications.
- Latest successful code deployment is commit `2a29c3ed4d0dff7d2437563af60fa4de4e3aaff4` (PR #79: bounded EVM execution call tracing). Deployment `d6ee4b58-69bd-4630-a7b8-5364ad71d0ee` completed successfully on 2026-12-05.
- Production acceptance spot-check on 2026-12-05: the dashboard document and its JavaScript assets returned HTTP 200; the unauthenticated `/api/v1/auth/me` returned the expected HTTP 401. Railway recorded 18 2xx, 2 4xx and 0 5xx responses in the latest one-hour window. The web verification client could not independently fetch `/health` or `/ready`; broader authenticated browser and real-investigation acceptance remains outstanding.
- Super Admin bootstrap is pending the owner setting `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` directly in Railway; never send the password in chat.
- Password-recovery email is not operational until SMTP and the public reset URL are configured.
- Evidence upload scanning is configured fail-closed with ClamAV required, but a reachable ClamAV daemon has not yet been provisioned and tested. Evidence uploads may therefore be rejected.
- Backup/restore has not been tested. Do not claim disaster-recovery readiness.
- Branch protection is not enabled; owner action remains tracked in issue #117.

## Acceptance criteria (Section 21)

Items 1–3, 8–17, 19–20 met in code with automated tests. **Open:** 4–7 (Bitcoin/Ethereum/TRON and token transfers must pass *real* tests — run `py start_amlpro.py verify-networks` and real investigations, record in `TEST_RESULTS.md`), 18 (external security review). Risk weights need validation before production.


## Current roadmap checkpoint — 2026-12-11

Current roadmap authority remains [`ROADMAP.md`](ROADMAP.md), generated from [`docs/roadmap/roadmap.json`](docs/roadmap/roadmap.json). S4.5 is IN PROGRESS on `feat/s4-5-incident-examples`, based on `main` SHA `721e7ef15e8313e76a4d413ec23043a0357e2d76`. Focused Node UI tests: 9 passed; frontend syntax and roadmap-generation Actions passed at commit `69c65a919be2c9c9ee39dcd0caed0bf240d086bd` (run 48810511407). All exact-head CI checks subsequently passed at commit `1876cfdec9641427dbd02ff286d0f84a773615e7` (backend 1,042/1,042 on Linux and Windows; frontend/roadmap, security, live-network and browser checks green). Authorized production real-data verification remains pending. See [`docs/EXPLORER_INCIDENT_EXAMPLES.md`](docs/EXPLORER_INCIDENT_EXAMPLES.md). This does not change the historical snapshot table above or claim acceptance.
