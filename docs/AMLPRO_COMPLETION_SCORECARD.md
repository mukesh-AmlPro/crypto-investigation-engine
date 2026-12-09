# AMLPro — Evidence-Based Completion Scorecard

Audit date: 2026-12-06 · Audited `main` = `4a68912` · Recorded production deployment = `2a29c3e` (Railway, deployment `d6ee4b58`) · Auditor: Claude Code session (no production code changed by this audit)

## Headline

| Measure | Score | Meaning |
|---|---|---|
| **Development completion** (code + tests, merged or in CI-green PRs) | **82.7 / 100** | What is built and tested, wherever it lives |
| Development completion counting **`main` only** | 67.4 / 100 | What a deploy of `main` today would contain |
| **Production readiness** (deployment evidence only) | **6.2 / 100** | What is verified working in production |

Production readiness is low on purpose. The only production evidence is an owner-recorded Railway deployment of `2a29c3e` (10 commits behind `main`). Its spot-check showed the dashboard and JS returning 200 and an unauthenticated `/api/v1/auth/me` returning 401. **No feature has been accepted in production, and no staging environment exists.** Nothing in this audit is STAGING VERIFIED or PRODUCTION VERIFIED.

## Update 2026-12-06 (evening) — evidence since the audit above

The scores above are the audit snapshot of `4a68912` and are not recomputed here. Changes since then, each with evidence:

| Feature | Status now | Evidence |
|---|---|---|
| History cursor pagination & completeness contract (#136) | TESTED (on main), deployed | PR #190 (EVM nested Blockscout cursor, `rpc:0`, no silent restart, Etherscan page validation, 10,000-record limit marked bounded) and PR #192 (cross-page duplicate suppression, `provider_record_limit`). Live CI matrix on #190: EVM page 2 working with 0 overlap. Issue #136 closed |
| EVM common-funder clustering (PQ3) | TESTED (on main) | PR #191 (Codex; test file repaired and the `success` status bug fixed before merge), PR #193 adds the dashboard "Related wallets" card for UTXO and EVM. 8 feature tests |
| Network coverage | PRODUCTION VERIFIED (public smoke) | Production smoke run 47682922888 after deploy: 37 networks, 36 LIVE, 1 PARTIAL (bnb-smart-chain history), `persistent_storage: true` |
| Production deployment | Deployed from `main` by Railway after CI | GitHub deployment statuses `success`; production smoke runs after each deployment and every 6 h |

Signed-in feature acceptance in production (wallet profile, trace, DeFi decode) is still an owner step.

## Update 2026-12-07 — merged changes and current evidence

- The bounded call-frame gas profile and receipt-based fee fields from PR #197 are merged on main as `9a0c9fe`. Its feature tests and required CI passed before merge. No production acceptance is claimed.
- PR #202 is merged on main as `fdd779e`; route-target tests, responsive desktop/mobile assertions, and all six workflows passed (runs 47756745485–47756745836). PQ5 remains PARTIAL until owner deployment and live acceptance.
- PR #201 (free public BNB RPC fallback and failover on explicit topic-only `eth_getLogs` refusals) is merged with its regression tests; execution reverts do not fail over. BSC public RPC history probing saw HTTP 429 and optional ChainGate verification was rate-limited, so BSC remains PARTIAL. Do not count this as usable BSC history.
- PR #205 merged as `36042e2`; six workflows are green on final head `762bec5` (runs 47867423027, 47867423029, 47867423037, 47867422944, 47867423073, 47867424993). Backend and entitlement suites each passed 721 tests. The CI smoke does not record a live WebSocket event, so PQ9 remains PARTIAL and no real-time or production claim is made.
- PR #206 code head `126ded0` adds a pinned MIT Bitcoin mining-pool payout-address pack; all six workflows passed (runs 47870365816, 47870365914, 47870366136, 47870365867, 47870366071, 47870365783), with 722 backend tests passing. Entries remain community, medium-confidence, indirect evidence; the static snapshot does not close the broader label-coverage gap. Score totals are not recalculated.
- Completion totals above have not been recalculated in this update.

## Scoring rules

Points are only awarded for code, tests or deployment evidence. Documentation-only PRs (#122, #123, #121, #145, #63, #64 and the status-doc part of #147) score 0. A green, unrelated test suite is not counted as proof of a feature; each feature cites its own tests.

| Status | Development credit | | Production evidence | Production credit |
|---|---|---|---|---|
| TESTED (on main): feature tests pass in main CI | 1.0 | | PRODUCTION VERIFIED | 1.0 |
| TESTED (open PR, CI green) | 0.8 | | STAGING VERIFIED | 0.5 |
| TESTED (local only; CI pending or not run) | 0.6 | | In the deployed SHA, no feature-level acceptance | 0.1 |
| IMPLEMENTED: code present, no feature-specific test | 0.5 | | Not deployed | 0 |
| IN PROGRESS: partial or unmerged stale branch | 0.25 | | | |
| NOT STARTED | 0 | | | |

## Category summary

| Category | Weight | Development | Main only | Production |
|---|---|---|---|---|
| 1. Blockchain network integrations (23) | 25 | 22.66 | 22.66 | 2.50 |
| 2. Investigation engine, fund-flow graph & execution forensics | 20 | 17.88 | 13.50 | 1.15 |
| 3. Security, authentication, RBAC & Super Admin | 15 | 13.40 | 11.00 | 0.70 |
| 4. Monitoring, alerts & ingestion | 10 | 7.40 | 4.75 | 0.40 |
| 5. Cases, evidence & investigation assistant | 10 | 9.60 | 8.00 | 0.80 |
| 6. Frontend & investigator workspace | 10 | 6.85 | 3.25 | 0.55 |
| 7. CI/CD, QA & production deployment | 10 | 4.88 | 4.25 | 0.15 |
| **Total** | **100** | **82.7** | **67.4** | **6.2** |

## 1. Blockchain network integrations — 25 points (23 × 1.087)

Every network was checked separately by `backend/scripts/network_matrix.py` against real mainnet public sources on GitHub Actions. The sandbox cannot reach providers. Evidence comes from:
- run **47616613699** (`1397a28`, PR #147, 2026-12-06): **16 LIVE / 7 PARTIAL / 0 DEGRADED / 0 OFFLINE / 0 RATE_LIMITED**;
- earlier runs 47590382396 (15 LIVE, before the Cardano harness fix) and 47588010543 (16 LIVE);
- the `main`-based health smoke in run 47616166961: 16/23 LIVE.

All 23 adapters are on `main` (#29, `cf1e474`); none is removed or excluded. No network is production verified.

| # | Network | Family | Live matrix status (run 47616613699) | Dev credit | Points | Note |
|---|---|---|---|---|---|---|
| 1 | bitcoin | UTXO | **LIVE** | 1.0 | 1.09 |  |
| 2 | ethereum | EVM | **LIVE** | 1.0 | 1.09 |  |
| 3 | tron | Account | **LIVE** | 1.0 | 1.09 |  |
| 4 | bnb-smart-chain | EVM | **PARTIAL** | 0.7 | 0.76 | history remains unverified; public RPC probing rate-limited (HTTP 429) |
| 5 | polygon | EVM | **PARTIAL** | 0.7 | 0.76 | history needs Blockscout/Etherscan key |
| 6 | arbitrum-one | EVM | **PARTIAL** | 0.7 | 0.76 | history needs Blockscout/Etherscan key |
| 7 | optimism | EVM | **LIVE** | 1.0 | 1.09 |  |
| 8 | avalanche-c | EVM | **LIVE** | 1.0 | 1.09 |  |
| 9 | base | EVM | **PARTIAL** | 0.7 | 0.76 | history needs Blockscout/Etherscan key |
| 10 | sonic | EVM | **PARTIAL** | 0.7 | 0.76 | history needs Blockscout/Etherscan key |
| 11 | solana | Account | **LIVE** | 0.95 | 1.03 | 0 value transfers on sampled page; parsing of a real transfer page not shown in this run |
| 12 | litecoin | UTXO | **LIVE** | 1.0 | 1.09 | single history page (pagination not exercised) |
| 13 | bitcoin-cash | UTXO | **LIVE** | 1.0 | 1.09 |  |
| 14 | dogecoin | UTXO | **LIVE** | 1.0 | 1.09 | single history page (pagination not exercised) |
| 15 | xrp-ledger | Ledger | **LIVE** | 1.0 | 1.09 |  |
| 16 | cardano | UTXO | **LIVE** | 1.0 | 1.09 | harness empty-tip-block bug fixed in #147 `1397a28`; run 47616613699 LIVE with pagination and real tx ok |
| 17 | ton | Account | **LIVE** | 1.0 | 1.09 |  |
| 18 | polkadot | Substrate | **PARTIAL** | 0.7 | 0.76 | history needs free Subscan key |
| 19 | cosmos | Cosmos | **LIVE** | 1.0 | 1.09 | cursor fix only on PR #147 |
| 20 | near | Account | **LIVE** | 0.95 | 1.03 | 0 value transfers on sampled page; cursor fix only on PR #147 |
| 21 | stellar | Ledger | **LIVE** | 0.95 | 1.03 | 0 value transfers on sampled page |
| 22 | algorand | Account | **LIVE** | 1.0 | 1.09 |  |
| 23 | monero | Privacy | **PARTIAL** | 0.8 | 0.87 | partial by design (no history without view key); declared capabilities need a real-tx check |
| | **Total** | | 16 LIVE / 7 PARTIAL | | **22.66 / 25** | |

A PARTIAL scores 0.7 when the adapter is implemented and tested, balance and transactions are LIVE, and only history depends on a key the owner must supply. Monero scores 0.8 because it is partial by design. No PARTIAL is presented as LIVE.

## 2. Investigation engine, fund-flow graph & execution forensics — 20 points

| Feature | Pts | Status | Credit | Production | Issue | PR | SHA | Evidence |
|---|---|---|---|---|---|---|---|---|
| Wallet investigation, trace & history (all-network) | 3 | TESTED (on main) | 3.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #26 #29 #116 | `4a68912` | test_investigation_api, test_chains, test_*_adapter |
| History cursor pagination & completeness contract | 2 | TESTED (open PR, CI green) | 1.60 | not deployed | #136 | #146 (+#147 Cosmos/NEAR cursors) | `ac6853a / 6b8652a` | PR CI 5/5; test_account_pagination (8) |
| Fund-flow canvas / graph explorer backend | 3 | TESTED (on main) | 3.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #34 #35 #37 #56 #128 | `3d99f85` | test_fund_flow, test_canvas_export |
| Cross-chain bridge correlation (evidence-required baseline) | 1 | TESTED (on main) | 1.00 | in deployed SHA 2a29c3e, no feature acceptance | #138 | #35 #67(open dup) | `4a68912` | test_intel::test_crosschain_requires_bridge_evidence |
| #138 bridge evidence, counter-evidence & same-bridge rule | 1 | TESTED (open PR, CI green) | 0.80 | not deployed | #138 | #154 | `749baf6` | PR CI 5/5; 29 tests incl. exhaustive no-High property; negative control; Playwright 1366/390 |
| #138 multi-hop budgets, per-hop coverage, Hyperlane message-ID | 1 | IN PROGRESS | 0.25 | not deployed | #138 | #98 #113 (stacked, unmerged); #115 merged into stack only | `f7c77b4` | Hyperlane code not on main |
| UTXO co-spend clustering | 1.5 | TESTED (on main) | 1.50 | not deployed | - | #127 (dups #78 #124 open) | `e5f7f75` | test_clustering |
| Address risk scoring & sanctions-address screening | 2 | TESTED (on main) | 2.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #49 | `4a68912` | test_screening, test_intel_review; risk weights not yet validated |
| Token flow & approvals (ERC-20/NFT/Permit2) | 1 | TESTED (on main) | 1.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #46 #70 | `4a68912` | test_token_flow, test_approvals |
| EVM execution call trace | 1.5 | TESTED (on main) | 1.50 | in deployed SHA 2a29c3e, no feature acceptance | #137 | #79 (dup #69 open) | `2a29c3e` | test_evm_execution |
| Execution forensics: capability matrix, reverts, logs, state diff | 2 | TESTED (open PR, CI green) | 1.60 | not deployed | #137 | #153 | `d0b45f4` | PR CI 5/5 green; 9 new tests; Playwright 1366/390 |
| Contract ABI inspection | 0.5 | TESTED (on main) | 0.50 | not deployed | - | #130 (dup #72 open) | `055a448` | test_chains / test_intel ABI tests |
| Read-only EVM simulation | 0.5 | IN PROGRESS | 0.12 | not deployed | #137 | #131 (dup #74, #93 #94) | `1eb5d5f` | conflicts with #153 'simulation not_supported' — owner decision needed |

## 3. Security, authentication, RBAC & Super Admin — 15 points

| Feature | Pts | Status | Credit | Production | Issue | PR | SHA | Evidence |
|---|---|---|---|---|---|---|---|---|
| Authentication, password policy, lockout, recovery | 3 | TESTED (on main) | 3.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #22 #23 | `4a68912` | test_auth, test_hardening |
| MFA, sessions, idle timeout, step-up auth | 2 | TESTED (on main) | 2.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #24 #25 | `4a68912` | test_mfa, test_sessions_stepup |
| RBAC (Super Admin + Investigator) & case isolation | 2 | TESTED (on main) | 2.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #22 #38 | `4a68912` | test_role_migration, test_security_perimeter, test_audit |
| Super Admin control centre & recovery command | 2 | TESTED (on main) | 2.00 | not deployed | - | #44 #54 | `4a68912` | test_control_centre, test_mfa; prod bootstrap password not set |
| Tamper-evident audit, evidence vault, malware scan, key re-encryption | 2 | TESTED (on main) | 2.00 | not deployed | - | #24 #25 | `4a68912` | test_audit, test_evidence_vault, test_malware_rekey; ClamAV not reachable in prod |
| Security test matrix, auth perimeter, CORS, secret scan, stored-XSS browser test | 2 | TESTED (open PR, CI green) | 1.60 | not deployed | #143 | #149 | `94580ec` | PR CI 6/6 incl. Chromium XSS |
| Free tier / entitlements, billing-ready with payments DISABLED | 1 | TESTED (open PR, CI green) | 0.80 | not deployed | #132 | #133 | `31c41f2` | entitlement-tests green |
| External security review / penetration test | 1 | NOT STARTED | 0.00 | not deployed | - | - | `-` | owner/third party |

## 4. Monitoring, alerts & ingestion — 10 points

| Feature | Pts | Status | Credit | Production | Issue | PR | SHA | Evidence |
|---|---|---|---|---|---|---|---|---|
| Watched-address monitoring & alert workflow | 4 | TESTED (on main) | 4.00 | in deployed SHA 2a29c3e, no feature acceptance | #139 | #42 | `4a68912` | test_monitoring (7) |
| Missed-page recovery & coverage-gap alerts | 2 | TESTED (local only; CI pending/not run) | 1.20 | not deployed | #139 | #151 (stacked on #133) | `7256ac6` | 8 tests, 440 local; main-targeted CI does not run on stacked PR |
| Safe multisig read-only monitor | 1.5 | TESTED (open PR, CI green) | 1.20 | not deployed | #142 | #148 | `07bfc77` | PR CI 5/5 incl. live Safe check |
| Pending mempool alerts | 1 | IN PROGRESS | 0.25 | not deployed | - | #75 #76 #77 (open, stale) | `bebe396` | not on main |
| Alert email delivery (SMTP) | 1.5 | IMPLEMENTED | 0.75 | not deployed | - | #42 | `4a68912` | code path exists, no SMTP test; SMTP not configured in prod |

## 5. Cases, evidence & investigation assistant — 10 points

| Feature | Pts | Status | Credit | Production | Issue | PR | SHA | Evidence |
|---|---|---|---|---|---|---|---|---|
| Case management (links, typed findings, decision) | 3 | TESTED (on main) | 3.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #51 | `4a68912` | test_case_management |
| Case report (PDF + SHA-256 hash, CSV, JSON) & history export | 2 | TESTED (on main) | 2.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #39 #51 | `4a68912` | test_case_report, test_history_export |
| Shared read-only investigations | 1 | TESTED (on main) | 1.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #43 | `4a68912` | test_sharing |
| Assistant heuristics, gaps & playbooks | 2 | TESTED (on main) | 2.00 | in deployed SHA 2a29c3e, no feature acceptance | #140 | #40 #41 | `4a68912` | test_assistant (10), test_completeness_playbooks |
| Evidence register, provenance, withheld claims | 2 | TESTED (open PR, CI green) | 1.60 | not deployed | #140 | #152 | `b3a318c` | PR CI 5/5; test_assistant_evidence |

## 6. Frontend & investigator workspace — 10 points

| Feature | Pts | Status | Credit | Production | Issue | PR | SHA | Evidence |
|---|---|---|---|---|---|---|---|---|
| Core dashboard pages (investigate, history, screening, monitoring, cases) | 3 | IMPLEMENTED | 1.50 | in deployed SHA 2a29c3e, no feature acceptance | - | #30 #57 | `4a68912` | test_dashboard (serving/CSP) + JS syntax only; no browser test on main |
| Graph explorer UI (minimap, filters, paths, PDF) | 1.5 | IMPLEMENTED | 0.75 | in deployed SHA 2a29c3e, no feature acceptance | - | #56 #128 | `3d99f85` | no browser test on main |
| Modern investigator workspace (desktop + 390px mobile) | 2.5 | TESTED (open PR, CI green) | 2.00 | not deployed | #132 | #133 | `31c41f2` | CI green; Playwright 1366/390 no overflow (local) |
| Public website / home page | 1 | TESTED (on main) | 1.00 | in deployed SHA 2a29c3e, no feature acceptance | - | #52 #59 #62 | `4a68912` | test_public_site |
| Explorer utilities (calldata decoder, explorer links) | 1 | TESTED (open PR, CI green) | 0.80 | not deployed | #141 | #150 | `d2c43f0` | PR CI 5/5; test_utilities |
| Real-browser QA automation | 1 | TESTED (open PR, CI green) | 0.80 | not deployed | #143 | #149 (#119 merged into stack only) | `94580ec` | Chromium XSS job green on PR |

## 7. CI/CD, QA & production deployment — 10 points

| Feature | Pts | Status | Credit | Production | Issue | PR | SHA | Evidence |
|---|---|---|---|---|---|---|---|---|
| PR CI gates (tests, syntax, security, dependency audit, live smoke) | 2 | TESTED (on main) | 2.00 | not deployed | #143 | - | `4a68912` | 5/5 green on main |
| Scheduled 23-network matrix & health | 1.5 | IMPLEMENTED | 0.75 | not deployed | #143 | #147 (matrix script) | `6b8652a` | daily cron on main but no scheduled run recorded; matrix only on PR |
| Branch protection on main | 1 | NOT STARTED | 0.00 | not deployed | #117 | - | `-` | API: 'Branch not protected' (owner action) |
| Railway production deployment | 1.5 | TESTED (on main) | 1.50 | in deployed SHA 2a29c3e, no feature acceptance | - | #120 #123 | `2a29c3e (deployed)` | owner-recorded deploy d6ee4b58; dashboard 200 / auth 401; 10 commits behind main; not independently verifiable from sandbox |
| Staging environment | 1.5 | NOT STARTED | 0.00 | not deployed | - | - | `-` | no staging service exists |
| Production acceptance (health/ready, Super Admin bootstrap, SMTP, ClamAV, backup/restore, authenticated investigations) | 2.5 | IN PROGRESS | 0.62 | not deployed | - | #122 | `-` | backup tooling tested (test_backup); every acceptance item open |
## Duplicate, stacked and overlapping PRs

**Duplicates of work already merged to `main`.** These add no completion credit; the owner should close them.

| Open PR | Duplicates merged | Topic |
|---|---|---|
| #78, #124 (`dirty`) | #127 `e5f7f75` | UTXO co-spend clustering |
| #69 | #79 `2a29c3e` | EVM execution call trace |
| #71 | #129 `f66b8a8` | ERC-721/1155 history fallback |
| #72 | #130 `055a448` | Contract ABI inspection |
| #66 | #126 `d3da633` | Trace provenance/coverage |
| #65 | #125 `a48db44` | Network health status labels |
| #68 | #128 `3d99f85` | Graph coverage UI |
| #14 (not draft) | #29 `cf1e474` | XRP Ledger adapter |

**Duplicates of each other, neither merged:**
- #74 and #131: read-only EVM simulation. #131 is `clean`.
- #73 is the transaction inspector UI that depends on them.

**Stacked chains** (base is not `main`):
- #80 → #81 → … → #114: about 34 PRs. The root base `feat/evm-execution-call-tracing` was already merged as #79.
- #93 → #94 → #95/#96 → #97/#98: simulation, unified evidence, Hyperlane.
- #75 → #76, #77: mempool.
- #151 is stacked on #133.
- #115 (Hyperlane mailbox binding) and #119 (Chromium smoke QA) were merged into stack branches, not `main`, so their code is **not** on `main`.

**Overlaps among the current PRs:**
- #153 vs #131: #153 declares simulation `not_supported` (501), while #131 adds a simulator. One must win. This needs an owner decision.
- #146 vs #147: both edit `backend/app/chains/account.py`. #147 defines `InvalidCursor` via a guarded import so either merge order works.
- #149 vs #133: #149's RBAC matrix pins #133's three entitlement admin operations, and tolerates their absence.
- #145, #63 and #64 are roadmap/audit documents only, with 0 credit.

**Recommended merge order** (owner): #147 → #146 → #133 → #151 (retarget to `main` after #133) → #149 → #148 → #150 → #152 → #153 → #154. The 8-branch trial merge passed 502 tests; #153 still has to join it.

## Failed tests, defects and blockers

| Item | Evidence | Effect |
|---|---|---|
| No failing tests on `main` | 397 passed locally; main CI 5/5 green on `4a68912` | — |
| #153 CI | 5/5 green on `d0b45f4` (confirmed during this audit) | TESTED (open PR) |
| #151 not exercised by `main` CI | stacked base; only entitlement/syntax jobs ran; 440 local pass | scored TESTED (local) |
| Cardano matrix regression (FIXED) | run 47590382396 failed in harness discovery with IndexError on an empty tip block; fixed in #147 `1397a28`; run 47616613699 LIVE | resolved |
| Solana / NEAR / Stellar: 0 value transfers on the sampled page | run 47588010543 | transfer parsing not exercised live |
| 5 EVM networks + Polkadot PARTIAL | history needs Blockscout/Etherscan/Subscan keys | owner must add free keys |
| Branch protection | GitHub API: `Branch not protected` | #117 owner action |
| Scheduled matrix | daily cron on `main`; no scheduled run on record | #143 |
| Production | deployed SHA 10 commits stale; `/health` and `/ready` not externally verified; Super Admin bootstrap password not set; SMTP and ClamAV not configured; backup/restore not validated | owner actions |
| Risk weights | PROJECT_STATUS: weights need validation before production | analyst review |
| External security review | not started | owner / third party |

## Exact remaining work to reach 100%

### Development (currently 82.7)

| Work | Points gained | Who |
|---|---|---|
| Merge CI-green PRs #146 #133 #149 #148 #150 #152 #153 #154 (credit 0.8 → 1.0) | +3.0 | owner approves merge |
| Retarget #151 to `main` after #133, run full CI, merge (0.6 → 1.0) | +0.8 | Claude (CI) + owner merge |
| Supply free history keys: BSC, Polygon, Arbitrum, Base, Sonic, Polkadot, and re-run matrix to LIVE | +1.96 | owner keys, then Claude verifies |
| Sample real transfers for Solana/NEAR/Stellar; verify Monero declared capabilities with a real tx | +0.38 | Claude |
| #138 remainder: multi-hop budgets, per-hop coverage, Hyperlane message-ID on `main` (merging #154 adds +0.2) | +0.75 | Claude |
| Decide on simulation (#131 vs #153) and finish the chosen path | +0.38 | owner decision, then Claude |
| Real-browser tests for core dashboard pages and the graph explorer | +2.25 | Claude |
| Rebase/merge mempool alerts (#75–#77) and test SMTP delivery against a local SMTP sink | +1.5 | Claude |
| Scheduled 23-network matrix on `main` with a recorded run (#143) | +0.75 | Claude + owner merge |
| Branch protection on `main` (#117) | +1.0 | owner |
| Staging environment | +1.5 | owner (free-tier only, no paid infrastructure without approval) |
| Production acceptance items (bootstrap, SMTP, ClamAV, backup/restore drill, authenticated investigations) | +1.88 | owner config, then Claude verifies |
| External security review | +1.0 | owner / third party |

### Production readiness (currently 6.2)

Production readiness reaches 100 only when each feature above is accepted on a verified deployment:
1. The owner authorises merges and a deploy of the merged `main`, and provides the real public URL.
2. Configure the bootstrap Super Admin, SMTP, ClamAV and provider keys as Railway secrets.
3. Externally verify `/health` and `/ready`.
4. Run the authenticated acceptance suite (login, MFA, investigate on all 23 networks, case and report, monitoring alert, share link, Super Admin) against staging and then production, recording the results here.

Until then no feature can be marked STAGING VERIFIED or PRODUCTION VERIFIED.

## Change log

| Date | Change | Development | Production |
|---|---|---|---|
| 2026-12-06 | Initial evidence-based audit (#153 CI confirmed green) | 82.0 | 6.2 |
| 2026-12-06 | Cardano harness fix (`1397a28`, run 47616613699: 16 LIVE / 7 PARTIAL); #138 bridge evidence PR #154 CI green | 82.7 | 6.2 |
