# AMLPro Master Execution Status

Persistent resume checkpoint for the master completion & deployment mission.
Every status below is backed by code, test or CI evidence recorded in this file.
Nothing is marked complete because a document says so.

Labels: **DONE** (merged + tests pass) · **READY** (on a PR branch, CI green, awaiting owner merge) ·
**IN PROGRESS** · **PENDING** · **BLOCKED** (exact dependency recorded).

## Session log

### Session 2026-12-05 (cloud session, Claude Code)

Environment facts for this session (they limit what can be verified here):

- Outbound network from the session sandbox allows GitHub only. Blockchain provider hosts
  (Blockstream, TronGrid, PublicNode, Solana RPC, XRPL Cluster, litecoinspace.org, ...)
  and `*.up.railway.app` are refused by the sandbox proxy (HTTP 403 at CONNECT).
- Consequence: live provider verification is done through the repository's GitHub Actions
  workflow `AMLPro Live Network Smoke Checks`, which runs on GitHub-hosted runners with
  normal internet access. No Railway credentials are available in this session.
- Repository rule (`docs/AMLPRO_AUTONOMOUS_BACKLOG.md`, "Status rules"): the autonomous
  workflow never merges to `main` and never deploys production. Merges are left to the owner.

## Phase 0 — audit (verified 2026-12-05)

`main` head at audit: `4a68912fedd5372960259a541e6083e41501a2e6`
("Replace paid Codex automation with free validation").

| Item | Verified state | Evidence |
|---|---|---|
| Backend tests on `main` | 397 passed | `cd backend && python -m pytest tests -q` (Python 3.13, this session) |
| Networks implemented | 23 adapters in `backend/app/chains/registry.py`; all 12 core targets present | `ORDER` list |
| PR #146 wallet-history pagination (issue #136) | open, draft, 32 commits, mergeable `clean`; all 5 CI checks **success** on head `2406e47e` | GitHub Actions runs 47583115022/024/086/101 |
| PR #145 master audit + automation roadmap | open, draft, docs only, mergeable `clean`; all 5 CI checks success on head `ceb5bce1` | check-runs on head |
| PR #133 investigator workspace (issue #132) | open, draft, 176 commits, **mergeable `dirty` (conflicts with `main`)**; head `7c15407d` has only `entitlement-tests` + `syntax` checks | PR API |
| PR #133 scope | broader than its title: adds `app/entitlements.py`, `app/blockchain/metering.py` (free-tier quotas), screening/monitoring/backup changes, `frontend/workspace.css` | PR files API |
| Open draft PRs #106–#114, #124, #131 | older feature drafts (Uniswap V4, Balancer V2, Hyperlane, UTXO co-spend, EVM simulation); not yet re-audited | PR list |
| Issues | open: #117, #132, #136–#144 | issues API |
| Latest live smoke (PR #146 head, GitHub runner) | **15/23 networks LIVE** against default public sources; per-network table was only in the step summary/artifact | job log of run 47583115022 |
| Production | `PROJECT_STATUS.md` records Railway service `amlpro-trace-api` deployed from `2a29c3ed` on 2026-12-05. The public URL is **not recorded anywhere in the repository** and could not be reached from this sandbox | repo grep; proxy refusal |

## Verified 23-network capability matrix (live, GitHub-hosted runner)

AMLPro supports **23 networks** (`backend/app/chains/registry.py` `ORDER`). All 23 are required; none is
excluded. Earlier "12 core" and "18/23" figures in older notes are historical only.

Source: `backend/scripts/network_matrix.py`, step "Verify the 23-network capability matrix" of the workflow
*AMLPro Live Network Smoke Checks*, run [47588010543](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47588010543)
on PR #147 head `d48a04e`, 2026-12-06, default public sources, **no provider keys**.
Re-run: Actions → "AMLPro Live Network Smoke Checks" → Run workflow (branch `amlpro/master-execution-status`).

For each network the matrix checks independently:
- validation (offline valid vectors plus a corrupted address that must be rejected);
- live status;
- balance;
- history page 1 with provenance (`source` plus `retrieved_at`);
- pagination (page 2 and overlap);
- transaction lookup on a **real** hash taken from history or recent chain activity (up to 3 hashes are tried, and each failure is recorded).

Samples are discovered from recent on-chain activity where the registry sample is not representative. No data is fabricated.

Classification:
- **RATE_LIMITED**: any check was rate-limited.
- **OFFLINE**: status failed.
- **DEGRADED**: a check failed.
- **LIVE**: balance, history and transaction lookup all verified.
- **PARTIAL**: anything else, for example a free key is needed or a capability is limited by design.

| # | Network | Family | Status | Validation | Status/block | Balance | History | Pagination | Tx lookup | Evidence (latest run) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | bitcoin | UTXO | **LIVE** | ok | 978946 | ok | ok | ok | ok | 25 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 2 | ethereum | EVM | **LIVE** | ok | 26567573 | ok | ok | ok | ok | 100 transfers on page 1 (50 token), complete_history=False, next_cursor=yes |
| 3 | tron | Account | **LIVE** | ok | 88614168 | ok | ok | ok | ok | 10 transfers on page 1 (10 token), complete_history=False, next_cursor=yes |
| 4 | bnb-smart-chain | EVM | **PARTIAL** | ok | 137667160 | ok | needs key | - | unverified |  |
| 5 | polygon | EVM | **PARTIAL** | ok | 98541002 | ok | needs key | - | unverified |  |
| 6 | arbitrum-one | EVM | **PARTIAL** | ok | 530612792 | ok | needs key | - | unverified |  |
| 7 | optimism | EVM | **LIVE** | ok | 160459111 | ok | ok | ok | ok | 55 transfers on page 1 (50 token), complete_history=False, next_cursor=yes |
| 8 | avalanche-c | EVM | **LIVE** | ok | 102337565 | ok | ok | ok | ok | 17 transfers on page 1 (10 token), complete_history=False, next_cursor=yes |
| 9 | base | EVM | **PARTIAL** | ok | 66633125 | ok | needs key | - | unverified |  |
| 10 | sonic | EVM | **PARTIAL** | ok | 83676252 | ok | needs key | - | unverified |  |
| 11 | solana | Account | **LIVE** | ok | 477979648 | ok | ok | ok | ok | 0 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 12 | litecoin | UTXO | **LIVE** | ok | 3225027 | ok | ok | single page | ok | 1 transfers on page 1 (0 token), complete_history=True, next_cursor=no |
| 13 | bitcoin-cash | UTXO | **LIVE** | ok | 980465 | ok | ok | ok | ok | 10 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 14 | dogecoin | UTXO | **LIVE** | ok | 6486549 | ok | ok | single page | ok | 4 transfers on page 1 (0 token), complete_history=True, next_cursor=no |
| 15 | xrp-ledger | Ledger | **LIVE** | ok | 108792348 | ok | ok | ok | ok | 2 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 16 | cardano | UTXO | **LIVE** | ok | 14291559 | ok | ok | ok | ok | 11 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 17 | ton | Account | **LIVE** | ok | 109954724 | ok | ok | ok | ok | 10 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 18 | polkadot | Substrate | **PARTIAL** | ok | 34182617 | ok | needs key | - | unverified |  |
| 19 | cosmos | Cosmos | **LIVE** | ok | 34195424 | ok | ok | ok | ok | 10 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 20 | near | Account | **LIVE** | ok | 227737251 | ok | ok | ok | ok | 0 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 21 | stellar | Ledger | **LIVE** | ok | 65846173 | ok | ok | ok | ok | 0 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 22 | algorand | Account | **LIVE** | ok | 67614501 | ok | ok | ok | ok | 9 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 23 | monero | Privacy | **PARTIAL** | ok | 3821613 | n/a (design) | n/a (design) | n/a (design) | ok | 7be0834f8bf2f8f96165599e31c54b999d45cff2ea0025f1c52aa1673ad16b14 status=confirme |

**Summary: LIVE 16 · PARTIAL 7 · DEGRADED 0 · RATE_LIMITED 0 · OFFLINE 0 (of 23).**

Trend on the same matrix:
- Run on `a97ba8f`: 11 LIVE, 9 PARTIAL, 3 DEGRADED.
- Run on `1cb26d4`: 11 LIVE, 10 PARTIAL, 2 DEGRADED.
- Run on `c4e471a`: 15 LIVE, 8 PARTIAL.
- Run on `d48a04e`: 16 LIVE, 7 PARTIAL.

PARTIAL networks and their exact remedy (status, balance and validation work on all of them):

| Network | Why not LIVE | Remedy (owner, free tier, never committed) |
|---|---|---|
| BNB Smart Chain, Polygon, Base, Sonic | public RPC refuses topic-only `eth_getLogs`; public Blockscout hosts answer 403 bot protection from CI; no history means no real tx sample | `AMLPRO_BLOCKSCOUT_API_KEY` (Blockscout PRO, free) or `AMLPRO_ETHERSCAN_API_KEY` (Etherscan V2, free) |
| Arbitrum One | Arbitrum JSON-RPC HTTP 403 after the explorer fallback | same keys |
| Polkadot | address history requires Subscan | `AMLPRO_SUBSCAN_API_KEY` |
| Monero | addresses, amounts and counterparties are hidden by protocol design; tx lookup **is** live | none: limitation by design, shown as such in the UI |

Specific rechecks requested by the owner:

- **Cosmos** (DEGRADED → LIVE). Page 2 used to get HTTP 5xx, because the SDK errors on an out-of-range page of an exhausted search.
  - History now keeps per-search cursor state (`<page>:<sr>`) and re-queries only searches that filled the previous page.
  - Discovery looks back 8 blocks for a real MsgSend.
- **NEAR** (DEGRADED → LIVE). NearBlocks answered 422 to page-number pagination.
  - NEAR history now uses NearBlocks' own opaque cursor, labels provenance `NearBlocks API`, and explains pages that hold only contract calls.
- **Stellar**: LIVE. Discovery now accepts any recent payment operation type.
- **Algorand**: LIVE.
- **Monero**: PARTIAL by design. Address validation now verifies the Keccak-256 checksum.
- **Bitcoin Cash**: LIVE.

Other fixes made during this matrix work:
- **Optimism** (PARTIAL → LIVE). The public RPC answered balances but refused tx lookups (403) from CI. EVM tx lookup now falls back to the network's public Blockscout transaction API, labelled `source=Blockscout` with the RPC refusal recorded.
- **Avalanche**: one hash from Routescan history was not found on RPC; a second real hash verified.
- **Cardano**: discovery now prefers `addr1` payment addresses.
- **TON**: discovery now skips masterchain system accounts.
- **Solana**: discovery now uses a signer and signature from a finalized block.
- **EVM**: addresses now enforce EIP-55 when mixed case.

Caveat: on Solana, NEAR and Stellar the sampled history page held 0 value transfers (program or contract calls only), so the normalisation of transfers on those three was verified by unit tests, not by this live run.

## Phase status

| Phase | Status | Notes |
|---|---|---|
| 0 Audit | DONE (this file) | |
| 1 23-network engine | IN PROGRESS (16 LIVE / 7 PARTIAL, 0 failing) | Adapters exist for all 23. The strict 23-network matrix runs in CI (section above): 0 DEGRADED/OFFLINE. The remaining PARTIALs need free provider keys (6) or are limited by design (Monero). PR #146 (cursor pagination) is READY. |
| 2A Graph / multi-hop (#138) | PARTIAL in `main` | trace, fund-flow canvas, path finding, provenance exist; cross-chain needs bridge evidence |
| 2B Execution forensics (#137) | PARTIAL in `main` | bounded EVM callTracer (`app/intel/evm_execution.py`); simulation in draft PR #131 |
| 2C Inflow monitoring (#139) | READY (PR #151, stacked on #133) | polling monitor and alert workflow; freshness and concurrent idempotency (#133); bounded missed-page recovery and explicit `coverage_gap` alerts; tests for outages, replay, reorg and idempotency |
| 2D Evidence-first assistant (#140) | READY (PR #152) | rules engine labelled as not generative AI; an evidence register maps every finding to chain, tx, source, retrieval time and coverage; unsupported findings withheld; provider failure is explicit |
| 2E Explorer utilities (#141) | READY (PR #150) | offline call-data decoder (standard interfaces / pasted ABI, unknown selectors never guessed), validated explorer links, page; Chromium 1366/390 px fit |
| 2F Safe multisig monitoring (#142) | READY (PR #148) | read-only module, page, alerts; live: Safe Transaction Service reachable on 6/7 networks, Ethereum HTTP 429 without key |
| 3 Enterprise security | READY (PR #149; browser stored-XSS check added, one finding fixed) | `docs/SECURITY_TEST_MATRIX.md`; exhaustive 165-operation auth perimeter test; CORS test; secret scan in CI. Remaining: browser XSS test, exhaustive admin-RBAC test, external review |
| 4 Super Admin + free tier | READY (PR #133) | entitlements/metering + Super Admin quota UI on PR #133; `Commercial Entitlements Tests` green. Payment collection: none exists (disabled by absence) |
| 5 Workspace / website (#132) | READY (PR #133) | conflicts resolved (`04ebfcb`), 5/5 CI green. Mobile: every page of `main` overflows at 390px (1302px layout) — re-check after #133 merges |
| 6 CI/CD (#117, #143) | PARTIAL | 5 workflows exist; branch protection (#117) needs owner action |
| 7 QA | PENDING | |
| 8 Deployment | BLOCKED | no Railway access from this session; owner must merge + deploy, or grant access |
| 9 Public URL verification | BLOCKED | public URL unknown to the repo; sandbox cannot reach Railway hosts |

## Blockers (owner action required)

1. **Public URL**. Record the Railway public domain for `amlpro-trace-api` in this file (it is not secret). Without it the deployed site cannot be verified.
2. **Merges to `main` and the production deploy** are the owner's decision. The repository rule forbids the autonomous workflow from merging or deploying.
3. **Super Admin bootstrap**: the owner sets `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` in the Railway variables.
4. **Branch protection (#117)** is a repository admin setting.
5. **Free provider keys** turn the last 6 key-dependent PARTIAL networks LIVE (see the matrix): `AMLPRO_BLOCKSCOUT_API_KEY` or `AMLPRO_ETHERSCAN_API_KEY` for BSC, Polygon, Arbitrum, Base and Sonic, and `AMLPRO_SUBSCAN_API_KEY` for Polkadot. Optional: `AMLPRO_SAFE_API_KEY`, because the Safe service rate-limited Ethereum. Set them as Railway variables and GitHub Actions secrets; never commit them.

## Recommended merge order (owner action — repository rule forbids autonomous merges)

Combined trial merge of all eight branches on `main` `4a68912`, in this order:
- no conflicts, and **502 backend tests pass**;
- the browser stored-XSS check is clean;
- in Chromium at 390px, the overview, wallet, transaction, utilities, Safe, watchlist, cases and labels pages have no page-level overflow.

1. **#147**: 23-network matrix, status file, Cosmos/NEAR pagination, EVM tx Blockscout fallback, EIP-55 and Monero checksums.
2. **#146**: wallet-history pagination (#136).
3. **#133**: investigator workspace, entitlements and mobile layout (#132).
4. **#151**: monitoring missed-page recovery (#139). It is stacked on #133: retarget it to `main` after #133 merges, then its CI runs.
5. **#149**: security test matrix, perimeter test, RBAC matrix and secret scan.
6. **#148**: Safe monitoring (#142).
7. **#150**: explorer utilities (#141).
8. **#152**: evidence-first assistant register (#140).
9. Then re-run the full suite on `main` and the live smoke workflow. Railway deploys from `main`.

## Next exact execution step

1. Owner: merge in the order above, or say which PRs to merge, and record the Railway public URL here.
2. Agent, after the merges:
   - rebase any remaining branch on `main`;
   - re-run the suite and the live 23-network matrix on `main`;
   - verify the public URL (`/ready`, `/dashboard/`, login, one live lookup per network family) from a GitHub-hosted runner, because the sandbox cannot reach Railway.
3. Open engineering items that need no owner input: the #137 and #138 gaps (execution-forensics capability matrix; cross-chain bridge evidence and counter-evidence) recorded in the phase table.

## Cycle log

| # | Cycle | Branch / PR | Commit | Result |
|---|---|---|---|---|
| 1 | Status file + per-network smoke evidence in CI log | `amlpro/master-execution-status` | `4fa60c4` | PR #147; CI all green; live smoke 8/12 core LIVE (table above) |
| 2 | PR #133: merge `main`, resolve conflict | `amlpro/modern-investigation-workspace` | `04ebfcb` | one doc conflict (backlog); 432 backend tests pass; `node --check` all frontend files pass. PR #133 + PR #146 trial merge: no conflicts, 443 pass |
| 3 | PR #146 review vs #136 acceptance | `amlpro/issue-136-wallet-history-pagination` | `ac6853a` | added truncation reason on provider failure (`provider_rate_limited`/`provider_error`), rate-limit test, first-page-failure test, API-level continuation / `invalid_cursor` 400 / bounds 422 / 429 test; 411 pass. Open #136 item: "no quota consumed on failure" lives in PR #133 entitlements (`test_entitlements.py`) — verify after both merge |
| 4 | Safe multisig monitoring (#142) | `amlpro/issue-142-safe-monitor`, PR #148 | `891187c` | 418 pass (21 new); CI 4/4 green; Chromium desktop+mobile run of the page; live Safe service 6/7 reachable (Ethereum 429) |
| 5 | Security test matrix + perimeter/CORS tests + secret scan | `amlpro/security-test-matrix`, PR #149 | `e501778` | 399 pass; found + fixed a leaking test route (FastAPI 0.165 wrapper); secret scan 0 findings |
| 6 | Mobile overflow on every page (#132) | PR #133 | `31c41f2` | `minmax(0,1fr)` shell/grid; Chromium 21/21 pages fit at 390 and 768px |
| 7 | 23-network matrix: Cosmos per-query cursor, NEAR NearBlocks cursor, discovery, multi-hash tx check | PR #147 | `aa4080c`, `1cb26d4` | 404 pass; live run 47587196823: 11 LIVE / 10 PARTIAL / 2 DEGRADED |
| 8 | Integration conflicts: Safe workflow step moved (#148), RBAC pins entitlement admin ops and tolerates branch order (#149) | PRs #148, #149 | `07bfc77`, `455af74` | five-branch trial merge clean, 477 pass |
| 9 | EVM tx Blockscout fallback, NEAR opaque cursor, Cosmos/Solana/NEAR/Stellar discovery | PR #147 | `c4e471a`, `d48a04e` | 407 pass; live run 47588010543: **16 LIVE / 7 PARTIAL / 0 DEGRADED** |
| 10 | Explorer utilities (#141) | `amlpro/issue-141-explorer-utilities`, PR #150 | `b2a4101`, `d2c43f0` | 404 pass (7 new); six-branch trial merge clean, 487 pass; Chromium 1366/390 px fit |
| 11 | Browser stored-XSS check plus a fix | PR #149 | `0d57385`, `94580ec` | **Finding:** label `source_url` accepted `javascript:` and was rendered as a link. CSP blocked execution. Now rejected on write and neutralised on read. New workflow `AMLPro Browser Security Check`; negative control reproduces the finding. 402 pass on the branch; six-branch trial merge 489 pass and XSS check clean |
| 12 | Monitoring missed-page recovery and coverage-gap alerts (#139) | `amlpro/issue-139-missed-page-recovery`, PR #151 (base #133) | `7256ac6` | 440 pass on #133 + change (8 new); seven-branch trial merge 497 pass |
| 13 | Evidence register for the assistant (#140) | `amlpro/issue-140-evidence-register`, PR #152 | `b3a318c` | 402 pass (5 new); eight-branch trial merge 502 pass; XSS check clean; 8 pages fit at 390px |
