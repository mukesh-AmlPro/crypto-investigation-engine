# AMLPro Autonomous Development Backlog

This backlog is the execution queue for the repository's autonomous engineering workflow. Statuses must reflect code and test evidence, not aspirations.

## P0 — Stabilize existing foundations
- [x] Diagnose and fix the full-backend regression failures in entitlement metering and intelligence/sanctions response contracts; preserve meaningful assertions. Verified by the 420-test backend suite.
- [x] Verify entitlement reservation/release behavior for persisted users, tenant isolation, concurrency, monthly period boundaries, and failed provider requests. Dedicated entitlement tests and full regression suite pass.
- [x] Audit wallet and transaction search routes for server-side quota enforcement; validation failures and provider errors release reservations. Legacy route metering, intel routes, approval/scam-network and sanctions screening have regression coverage.
- [x] Add authenticated dashboard usage/plan counters and Super Admin quota configuration UI, matching the existing API and role model. Backend/API and frontend syntax checks pass.
- [x] Verify authentication, MFA, password recovery/change, session security, RBAC, tenant isolation, audit trail, and API rate limits with regression tests. Covered by the current backend/security test workflows.

## P1 — Investigation product completeness
- [ ] Improve wallet/address intelligence with source provenance, confidence, and clear data freshness.
- [ ] Improve transaction forensics: normalized transfers, logs/events, internal calls, gas, and balance/state deltas where providers support them.
- [ ] Improve bounded multi-hop fund-flow tracing and graph usability, including pagination and explicit data limitations.
- [ ] Improve cross-chain correlation only when supported by bridge/contract evidence; never infer a bridge solely from amount/time similarity.
- [ ] Improve case workflows, evidence integrity, analyst notes, timelines, exports, and auditable collaboration.
- [ ] Improve blockchain address/transaction sanctions screening with dataset provenance, update status, historical exposure, and false-positive controls.
- [ ] Improve watchlists and polling-based monitoring with clear polling limitations, alert lifecycle, and reliable deduplication.

## P2 — Security intelligence and enterprise readiness
- [ ] Add token-approval risk diagnosis and contract interaction context where chain/provider support exists.
- [ ] Add verified contract source/ABI and proxy-upgrade context only where reliable source evidence exists.
- [ ] Add execution/call-tree and state-diff views with strict provider capability checks and bounded resource use.
- [ ] Add tenant-safe evidence storage, retention controls, access logging, and backup/restore verification.
- [ ] Add operational health checks, structured observability, dependency/security scanning, and disaster-recovery runbooks.

## P3 — Commercial launch readiness
- [ ] Complete configurable Free plan quotas and user-visible usage/reset messaging; paid checkout remains disabled until explicitly enabled.
- [ ] Add admin-managed plan assignments and auditable quota changes.
- [ ] Verify staging deployment, smoke tests, rollback, database backup, and production release checklist.
- [ ] Complete accessibility, responsive UI, browser compatibility, and end-to-end workflows for public website and authenticated workspace.

## Status rules
- Mark an item complete only after code is merged into the development branch and its tests pass.
- Use a progress note for partial work; do not mark partially implemented capabilities complete.
- Keep blocked tasks checked as open and record the exact dependency.
- Never merge to the default branch or deploy production through the autonomous workflow.

## Parity queue (owner directive, 2026-12-06)

The owner supplied a master directive: build independent AMLPro equivalents of publicly documented MetaSleuth and BlockSec features (no copied code, data, branding or designs); done means working on the live site, not merged code. Exclusions stay: no Academy, no person/PEP/KYC screening, no JRA or STR/SMR studio, no signing or transfers, read-only. Agents take the first open item, one PR each, with tests, and update this list in the same PR.

| ID | Module | Item | Status | Evidence |
|---|---|---|---|---|
| PQ1 | Website | Auto-playing product tour (6 scenes) and 8-module grid | DONE | PR #172, deployed `e51c6d5` |
| PQ2 | Explorer | Receipt-based balance changes per address (ERC-20 Transfer, WETH Deposit/Withdrawal, NFT list, top-level value and gas fee); works on any standard RPC | VERIFIED | PR #173, `tests/test_balance_changes.py`; live run 47651154953: real transactions decoded on Ethereum, Arbitrum, Optimism, Polygon, Avalanche, Unichain |
| PQ3 | Trace | EVM wallet clustering (account model, evidence-based, never claimed as ownership proof) | IMPLEMENTED (Codex + Claude) | PR #191 merged after fixes (broken test file, EVM `success` status never matched); PR #193 dashboard card "Related wallets (heuristic)" for UTXO co-spend and EVM common funder |
| PQ4 | Website | Dedicated public product pages `/products/<module>` linked to the workspace | IMPLEMENTED (Claude) | PR #174: 8 pages with per-capability status (Available/Partial/Not yet), stated limits and a workspace link; home module cards link to them; `tests/test_product_pages.py`; Playwright 1366/390 px: no errors, no overflow |
| PQ5 | Workspace | Dashboard visual refresh: overview, cards, consistent components | PARTIAL | Gold theme across dashboard, login, share (PR #181); phone menu (PR #184). PR #202 merged as `fdd779e`; backend route-target test and responsive UI sweep assertions passed in all six workflows (runs 47756745485–47756745836). Still PARTIAL until the owner deploys and verifies the live workspace |
| PQ6 | DeFi | MEV and sandwich indicators (heuristic, labelled as such) | IMPLEMENTED | `app/intel/mev_proxy.py`, Transaction page card; live check in CI smoke (informational) |
| PQ7 | Explorer | Proxy contract detection (EIP-1967 slots) and implementation lookup | IMPLEMENTED | EIP-1967 impl/admin/beacon, EIP-1822, legacy OZ, EIP-1167, Safe; Explorer utilities card. VERIFIED live in CI (PR #185): USDC detected as legacy OpenZeppelin proxy with its implementation |
| PQ8 | Portfolio | USD valuation: only with a free, attributable price source; otherwise stays absent (never shown as zero) | BLOCKED: free source to be evaluated | |
| PQ9 | Monitor | Event subscriptions where a free provider supports them, polling fallback, clearly labelled | PARTIAL | PR #205 merged as `36042e2`; six CI workflows green on final PR head `762bec5` (backend and entitlement suites each passed 721 tests). BNB `newHeads` only triggers history checks (5-minute throttle); `real_time: false`; polling fallback. Live WSS event and production verification remain unobserved. |
| PQ10 | Labels | Larger sourced label set (licence-checked public sources only) | IN PROGRESS | PR #206 code head `126ded0` passed all six workflows (runs 47870365816, 47870365914, 47870366136, 47870365867, 47870366071, 47870365783); backend suite 722 passed. 201 Bitcoin mining-pool payout-address labels from MIT-licensed `bitcoin-data/mining-pools`, pinned to `0158b59`; COMMUNITY LABEL / medium confidence / indirect, not ownership proof. Static 2026-06-30 snapshot; PQ10 remains PARTIAL. |
| PQ11 | Explorer | Transaction simulation: needs a free simulation-capable RPC; until then the API answers 501 not_supported | BLOCKED | |
| PQ12 | Networks | BSC history, Sui GraphQL, Aptos resilience (see network table in the feature matrix) | PARTIAL | Sui re-enabled on public GraphQL (37 networks); XRPL fallback servers and OFFLINE rechecks (PR #187). BSC now has an additional free keyless public RPC endpoint and failover for the documented broad-log refusal; tests cover the provider refusal and fallback, but live history evidence is still pending. Full indexed history still needs the owner's free `AMLPRO_ETHERSCAN_API_KEY` in Railway. Aptos is LIVE in production |

Coordination: when two agents run, each marks the item it takes as ASSIGNED in its first commit, and takes a different open item from any ASSIGNED one.

Resume prompt for any agent: "Resume AMLPro. Read docs/AMLPRO_MASTER_PROGRESS.md and the parity queue in docs/AMLPRO_AUTONOMOUS_BACKLOG.md, check open PRs and CI on main, take the first open item, implement it with tests in one PR, update the queue, and continue. Follow every hard limit in the master progress document."
