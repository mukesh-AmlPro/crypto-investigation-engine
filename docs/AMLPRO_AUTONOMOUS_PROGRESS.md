# AMLPro Engineering Progress

## 2026-12-05 — Search quota coverage

- Extended server-side monthly quota reservations to the authenticated fund-flow endpoint (`GET /intel/flow/{network}/{address}`) and bounded multi-hop trace endpoint (`POST /intel/trace`), using the wallet-search allowance.
- Extended transaction-search metering to the optional EVM execution trace endpoint (`GET /intel/tx/{network}/{tx_hash}/execution`).
- Failed provider/validation operations release their reservation; successful operations consume it.
- Existing wallet profile, CSV export, wallet report, and transaction investigation metering remains in place.
- Validation: source-level review only in this session. Automated tests have not yet been run; do not treat this change as verified until CI completes.
- Remaining risks: audit other blockchain investigation routers for equivalent unmetered provider-backed search paths; add focused route tests for quota exhaustion and release behavior.

## 2026-12-05 — Regression diagnosis and test fixture repair

- CI initially exposed a test-fixture mismatch: the authenticated API test dependency returned a synthetic `admin-1` principal that was not persisted in the isolated database, while usage reservations correctly enforce a foreign key to real users.
- Updated the shared API test fixture to seed that test-only principal in the isolated test database before overriding authentication. This preserves the production foreign-key integrity instead of weakening the schema.
- The wallet intelligence, flow, report and trace failures in that run were downstream of the same reservation foreign-key error; the sanctions-field assertions were not evidence of a missing production response field.
- Validation: a new CI run is required after this fixture repair. Do not mark the regression suite complete until the new run passes.


## 2026-12-05 — Continued regression fixes and Super Admin quota visibility

- CI run 29 confirmed the dedicated entitlement tests pass and 398 backend tests pass, with one remaining failure: the control-centre overview test received 401 after its broad test-auth fixture was correctly excluded from that module.
- Corrected the control-centre test to explicitly provide a test Super Admin dependency override for the overview request; the override is removed in a finally block.
- Excluded role-migration and control-centre tests from the shared synthetic-user fixture so migration tests can create their own legacy users table and dashboard counts reflect only records inserted by the test.
- Moved the contract-inspection quota reservation until after the adapter capability check. Unsupported non-EVM requests now return the documented 501 without attempting a database reservation or consuming quota.
- Added authoritative monthly quota-ledger totals (consumed and active reservations, excluding released reservations) to the Super Admin overview and dashboard.
- Added focused assertions for consumed/reserved/released quota states.
- Validation: run 29 is an earlier snapshot (398 passed, 1 failed); the final test-fixture and quota-dashboard commits are newer and have not yet received a CI run. Do not treat them as verified. The entitlement test step passed in run 29.

- Continued work while regression fixes were pending: Super Admin plan assignments are now tenant-scoped, and plan-limit/assignment changes require recent authentication and emit audit events.
- Added regression coverage for cross-tenant assignment denial and the two audit events.
- Added an authenticated account-security usage panel showing the user's active plan, UTC monthly period, consumed/reserved searches, remaining allowance, and the fact that checkout is disabled.
- Validation remains pending on these newest commits. The latest completed CI snapshot predates these changes; do not infer a pass from the earlier run.

- Added a Super Admin control-centre panel to edit monthly wallet and transaction search limits for each plan. The UI validates integer bounds, calls the existing server-enforced API, and requires fresh authentication; checkout remains disabled.
- Extended the Super Admin search-plan panel with tenant-scoped Investigator plan assignment controls. It reads only the current tenant's users/assignments and uses the existing step-up-protected, audited assignment API.

- Audited the older /api/v1/bitcoin, /ethereum, /evm, /tron, /solana, /chains, and /investigations route families. Added a shared path classifier and yield dependency so provider-backed balance/history/profile/fund-flow lookups reserve wallet quota, transaction lookups/index operations reserve transaction quota, and metadata/address validation endpoints do not consume search allowance.
- The shared dependency releases reservations for raised errors and cancellations, and consumes them after successful responses. Added mapping and integration tests for a successful legacy fund-flow request and a provider-unavailable transaction request.
- Latest CI for the new legacy-route metering test commit is running; no pass claim until its completion.

- Verification checkpoint: CI run 47 on commit 996398d passed the dedicated entitlement tests and the complete backend regression suite (400 passed, 1 upstream Starlette/httpx deprecation warning). Frontend syntax, security tests/dependency audit, live-network smoke, and trace backend workflows also passed on that same commit. This evidence does not cover later Super Admin plan-editor or legacy-route metering commits; their newer CI is tracked separately.

- Added persistent password-recovery throttling keyed by hashed account identifier and client IP. Throttled requests keep the same generic response as eligible requests, no additional reset token/email is generated, and the throttle event is visible in the Super Admin security overview. Added a regression test for the non-enumerating behavior.
- Password-recovery throttle storage now prunes keys older than two configured windows, preventing unbounded accumulation of hashed email/IP entries.
- The first legacy-route metering regression run reached 402 passing tests; its only failure was a malformed Ethereum transaction-hash fixture (missing the required 0x prefix), which caused address/hash validation to return 400 before the provider-unavailable branch. Corrected the fixture to use a valid EVM hash so the test exercises quota release on provider failure.

- Added transaction-level sanctions screening at POST /api/v1/intel/screen/transaction. It fetches one normalized transaction, extracts distinct participants from top-level sender/recipient and transfer/input/output/internal-call fields, validates addresses for the selected chain, screens up to 25 participants against the address sanctions dataset and reviewed intelligence labels, and discloses truncation/invalid participants. The endpoint uses the transaction-search quota and emits an auditable screening event. Added an integration test with test-only Bitcoin transaction fixtures.

- Extended wallet-search metering to batch address screening: each distinct valid address reserves one wallet search before provider work; failed provider-history lookups release their individual reservation; invalid/duplicate addresses do not consume quota. Batch reservations are rolled back if the allowance cannot cover the complete batch. Added a regression test for consumed/released counts.
- Transaction screening now maps unsupported adapters to 501 and provider outages to a generic 502 response; the transaction quota reservation is released in either failure case. Added a provider-outage release test.

- Added the transaction-screening UI to the authenticated screening workspace: network selector, transaction hash/signature input, screening action, participant results, status counts, invalid-address disclosure, and explicit participant-cap warning. It calls the new transaction screening API.
- The address-screening quota regression exposed one additional test-only identity mismatch: the pending-label screening test overrides authentication with inv-1 but had not persisted that principal. Seeded the investigator in its isolated database rather than weakening quota foreign keys.

- Verification checkpoint: the full backend suite passed on commit 0c282123 (406 passed, 1 Starlette/httpx deprecation warning). Frontend syntax and security checks also passed on that commit. The later fe6001 commit only updates this progress document. Commercial entitlement and live-network workflows are still tracked separately.

- Added regression coverage that invalid transaction hashes release rather than consume transaction quota, invalid/duplicate addresses do not overcharge, and a batch that exceeds the wallet allowance releases all pre-reserved entries instead of partially charging.
- Transaction screening now also extracts nested from/to, owner/spender/operator, contract and token addresses from event/log records, with a hard candidate cap. The UI displays transaction block/time/fee and links to provider provenance.

- Verification checkpoint: the full backend suite passed on commit 66c105a7 (409 passed, 1 Starlette/httpx deprecation warning). This includes the new quota edge-case tests and password-recovery throttling tests. Frontend syntax and security/dependency checks also passed on adjacent commits in this sequence. Newer plan-label UI changes are under a separate current CI run.

- Added CSV export for transaction sanctions screening, including participant address, status, reasons, sanctions classification, intelligence labels/source, and screening timestamp. Stale export is hidden while a new transaction screen is running.
- Transaction screening now maps malformed transaction identifiers to 422 and releases their reservation; provider outages remain generic 502 and unsupported adapters 501. Added a regression test for invalid-hash quota release.

- Expanded entitlement regression coverage for concurrent reservation races (12 parallel requests against a 3-search allowance), tenant isolation of usage records, and monthly period rollover. These tests are now part of the current backend CI run.

- Verification checkpoint: commit f248c3bc passed the full backend suite (410 passed, 1 Starlette/httpx deprecation warning), frontend syntax, security/dependency checks, and live-network smoke checks. The newer 8639a52 commit adds concurrency/tenant/month-boundary entitlement tests; its CI is still running.

- Added a manual refresh/retry control to the account quota panel so usage can be refreshed after searches without signing out or reloading the entire workspace; the control persists after panel re-render and API errors.

- Verification checkpoint: commit 8639a52 passed the full backend suite (413 passed, 1 Starlette/httpx deprecation warning), frontend syntax, security control tests, and dependency audit. The run includes the concurrent quota reservation, tenant-isolation, and monthly-rollover tests. Live-network smoke checks were superseded/cancelled by the next push; a prior commit f248c3bc passed those smoke checks.

- Verification checkpoint: commit 31824023 passed the full backend suite (413 passed, 1 warning), frontend JavaScript syntax, and security/dependency checks. The live-network smoke workflow for this commit is still in progress.

- Audited the EVM token/NFT/Permit2 approval investigation route, which performs provider-backed wallet history and log lookups. It now consumes one wallet-search quota per valid investigation, does not reserve for unsupported networks/invalid addresses, and releases on provider failure. Added success, validation-no-charge, and provider-failure-release tests.

- Extended quota coverage to the multi-victim scam-network graph investigation. Each distinct valid victim wallet reserves one wallet search; invalid/duplicate victims do not reserve; only successfully traced victims consume quota, and failed victim traces release their reservations. Added success, validation, and provider-failure tests.
- The first approval/scam-network quota test run exposed test-only assumptions: the validation tests queried a quota table before creating its schema, and a partial approval response was incorrectly expected to be a provider failure. The tests now initialize the ledger for zero-usage assertions and simulate an explicit ChainError for the release case; partial-but-valid coverage remains a successful charged investigation.

- Verification checkpoint: commit 6242858b passed the full backend suite (415 passed, 1 warning), frontend syntax, security controls, and dependency audit. The run includes EVM approval-investigation and multi-victim scam-network quota tests. Latest live-network smoke success remains the preceding commit 31824023; the 624 run's smoke workflow was superseded by a subsequent push.

- Corrected product-scope and README/status documentation: sanctions screening is explicitly in scope only for blockchain addresses and transaction participants; PEP/adverse-media/customer due diligence and the learning academy remain out of scope. Updated the competitor matrix and API/screening docs to match implemented capabilities and remaining gaps.

- Latest PR-head verification: commit 2188c077 passed the full backend suite (415 passed, 1 warning), frontend JavaScript syntax, security controls/dependency audit, and the dedicated commercial entitlement workflow. Live-network smoke checks are still running.

- Live-network smoke checks also passed on commit 2188c077 for all configured public blockchain sources. Together with the backend, frontend, security, dependency, and entitlement checks above, all current CI workflows for the PR head completed successfully; the subsequent be63a33 documentation-only commit does not change executable code.

## 2026-12-05 — Backup restore failure safety

- Reworked `restore_backup()` to stage the database, evidence directory, and included external audit checkpoint beside their destinations before replacing existing data.
- Restore now moves current data aside, installs staged paths, and on an installation error removes partial replacements and attempts to rename the previous data back. Temporary staged paths are cleaned up in the install/rollback path.
- Added a fault-injection regression test that forces evidence installation to fail after the database has been installed, then verifies the original database and encrypted evidence are restored.
- Updated the security operations runbook to describe staging, rollback attempts, and operator actions after a restore error.
- Validation on commit `0ffeef06`: dedicated commercial entitlement tests passed (6 passed); complete backend regression suite passed (419 passed, 1 upstream Starlette/httpx deprecation warning). Workflow run `47528544235` completed successfully. The later `69a6a7d2` commit changes only this progress/runbook documentation.
- Scope/limitation: rollback is best-effort across multiple filesystem paths, not a single cross-path atomic transaction. Keep the application stopped during restore and inspect the outcome after any error. No claim of cryptographic manifest authentication or immutable backup storage is made.

## 2026-12-05 — Restore staging cleanup and full CI verification

- Hardened restore preparation so a failed database/evidence/checkpoint staging copy removes partial `.restore-stage-*` artifacts before returning an error; live target data is not moved until all required staging copies succeed.
- Added fault-injection coverage for an evidence staging-copy failure and assertions that original target database/evidence remain present and temporary staging artifacts are removed.
- Validation on commit `d0e7f092`: backend regression `420 passed, 1 warning`; commercial entitlement tests `6 passed` plus complete backend regression `420 passed, 1 warning`; frontend syntax passed; security controls and dependency audit passed; configured public blockchain live-network smoke passed. GitHub Actions PR runs: `47528933428`, `47528933470`, `47528933478`, `47528933420`, `47528933461` — all completed successfully.
- Remaining warnings: upstream Starlette/httpx TestClient deprecation and GitHub Action Node.js 20 deprecation notices; neither failed the workflows.
- The CI run verifies the restore staging cleanup and rollback tests on the current development PR branch. The PR remains Draft/unmerged and production remains unchanged.

## 2026-12-05 — Transaction investigation route verification

- Added route-level coverage for transaction investigation when the transaction has no decoded transfers but does include top-level sender and recipient fields. Both participants are screened and included in risk calculation.
- Added execution-trace route tests for successful provider responses, unsupported providers, provider outages, invalid hashes, audit-event recording, and transaction quota consume/release behavior.
- Added transaction-investigation provider-failure and invalid-hash quota-release tests. The first test attempt exposed a fixture-isolation issue: the screening fixture patched the screening module's adapter factory but not the investigation route's separately imported adapter factory. The route tests now explicitly patch the route adapter factory and exercise deterministic fixtures.
- Validation: CI run [47543418045](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47543418045) passed the entitlement suite (6 passed) and full backend regression suite (432 passed, 1 upstream Starlette/httpx deprecation warning).
- The warning is from the test-client dependency integration, not an AMLPro test failure. Frontend syntax, browser-level behavior, accessibility, and deployment smoke checks remain separate validation tasks.

## 2026-12-05 — Wallet intelligence provenance and freshness

- Wallet profile history collection now preserves per-page provider provenance (source, source URL, retrieval timestamp) alongside the existing history coverage metadata.
- Wallet profile freshness now distinguishes provider retrieval time from report assembly time, includes the configured chain-cache TTL, and lists retrieval records separately for balance and history data.
- This avoids presenting the profile generation timestamp as if it were the provider's actual retrieval timestamp. Cached provider responses retain their original retrieval timestamp.
- Validation: CI run [47544058489](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47544058489) passed 6 entitlement tests and the full backend regression suite (432 passed, 1 upstream Starlette/httpx deprecation warning). Frontend syntax CI run [47544058368](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47544058368) also passed.
- Remaining: frontend should display the separate source retrieval timestamps in the wallet intelligence view; browser-level, accessibility, and live-provider freshness checks remain open.

## 2026-12-10 — GitHub Actions moved off the deprecated Node.js 20 runtime

- Every workflow run warned that `actions/checkout@v4` and `actions/setup-python@v5` target Node.js 20 and are being forced onto Node.js 24.
- Bumped to the first major versions whose `action.yml` declares `using: node24`: `actions/checkout@v5`, `actions/setup-python@v6`, `actions/setup-node@v5`, `actions/upload-artifact@v6` (checked in each tag's `action.yml`). Job names, steps and required check names are unchanged.
- Validation: all workflow files parse; the six required checks must pass on the PR head before merge.

## 2026-12-10 — Compound V3 (Comet) market events in DeFi intelligence

- `backend/app/intel/defi.py` decodes the eight Comet market events from `CometMainInterface.sol` (Supply, Withdraw, SupplyCollateral, WithdrawCollateral, TransferCollateral, AbsorbDebt, AbsorbCollateral, BuyCollateral). Comet's `Transfer` is skipped because it shares the ERC-20 Transfer signature. Only the public event signatures are used; no Comet source (BUSL-1.1) is copied.
- Base-asset amounts are scaled with the market's `baseToken()`, read at the transaction's block; if the provider cannot serve that state, the latest block is used and `base_token_read_at` says so.
- Absorb value fields are reported as `value_price_feed_units` (8 decimals). Comet computes them with the market's price feed, which is USD for most markets and ETH for ETH-denominated ones, so they are never labelled as dollars.
- `official_defi.json` gains 24 Comet market proxies on Ethereum, Arbitrum, Optimism, Polygon, Scroll, Mantle, Unichain and Base, copied from `compound-finance/comet` deployment roots pinned to `f766f51`. Linea and Ronin markets are skipped because AMLPro does not support those networks.
- Tests: `tests/test_defi.py` 18 passed (decode, Aave/Comet separation, short-data lookalike, official attribution, transaction-block and latest-block base token, lookalike contract stays SIGNATURE ONLY). Full backend suite 798 passed.
- Remaining: no live Compound transaction has been decoded in CI yet; this is fixture evidence only.

## 2026-12-10 — Pending Bitcoin transaction lifecycle (Phase B A16, Bitcoin part)

- `EsploraAdapter.pending()` returns the provider's unconfirmed transactions for an address (Esplora `/address/:a/txs/mempool`, max 50, no paging), each with its spent inputs as `<txid>:<vout>`.
- `EsploraAdapter.tx_lifecycle()` classifies a transaction: CONFIRMED (block, hash, confirmations from `/blocks/tip/height`), UNCONFIRMED (with inputs to watch), REPLACED (a watched input is now spent by a different transaction, read from `/tx/:prev/outspend/:vout`), NOT_FOUND (dropped, never broadcast or not propagated; no replacement claimed) and UNAVAILABLE (provider error or rate limit; no phase claimed).
- Routes: `GET /api/v1/intel/pending/{network}/{address}` (wallet search) and `GET /api/v1/intel/tx-lifecycle/{network}/{txid}` (transaction search, released when UNAVAILABLE); both audited; other networks answer 501 `not_supported`.
- Endpoint shapes follow Blockstream Esplora `API.md` (checked at `4600844`). Tests: `tests/test_pending_lifecycle.py` 11 passed with documented-shape fixtures; full backend suite 809 passed.
- Remaining for A16: workspace UI for the phases, the Safe threshold/MultiSend part, and a live provider observation of a replaced transaction.

## 2026-12-10 — Pending transaction card in the wallet workspace (Phase B A16)

- Bitcoin and Litecoin wallet pages show a "Pending transactions" card (`frontend/pending.js`). It loads the provider's mempool snapshot on request and offers "Check status" per transaction, which calls the lifecycle API with the inputs seen in the snapshot so a later replacement is still detectable after eviction.
- Phases are shown as text (Confirmed, Unconfirmed, Replaced by a conflicting spend, Not found, Provider unavailable: no phase claimed) with source and observation time; provider text is escaped.
- Tests: `scripts/tests/test_pending_ui.cjs` 4 passed (network gating, inputs forwarded, REPLACED and UNAVAILABLE rendering, escaping and empty state), added to the frontend workflow; backend suite passed.

## 2026-12-10 — Safe pending transactions use the current threshold and owners (Phase B A16, Safe part)

- `Safe.checkSignatures` reads the Safe's `threshold` at execution time, and `checkNSignatures` rejects a signer that is no longer an owner (GS026) (safe-global/safe-smart-account `contracts/Safe.sol` at `ec12a35`). AMLPro previously compared confirmations with the threshold recorded on the proposal, so a proposal could show `awaiting_execution` after the threshold was raised or a signer was removed.
- `safe_monitor.lifecycle()` now counts only distinct confirmations from current owners against the Safe's current threshold when both are known; each pending transaction carries a `threshold_note` when the recorded threshold differs or stale signers are present, and the Safe page shows it.
- Tests: `tests/test_safe_monitor.py` 25 passed (threshold raised and lowered, removed and repeated signers, inspect API note); full backend suite passed.


## 2026-12-10 — Advanced EVM provider capability matrix (Phase B A09)

- `backend/app/chains/evm_capabilities.py` probes, read-only and bounded, what the configured providers serve after endpoint failover; `scripts/evm_capability_matrix.py` runs it for all 22 enabled EVM networks in the live smoke workflow (informational, `continue-on-error`, artifact `evm-capabilities.json`). Results never change network status.
- First hosted observation: live smoke job in run 48400310539 on PR #243 head `b59350c`, keyless public providers. `ok` = well-formed answer, `no` = method refused, `pruned` = no archive state, `key` = provider answered HTTP 401/403, `down` = no answer.

| Network | Code | Storage | Address logs | eth_call | Gas estimate | Archive state (−100k blocks) | debug_traceCall | debug_traceTransaction |
|---|---|---|---|---|---|---|---|---|
| ethereum | ok | ok | ok | ok | ok | ok | down | no |
| bnb-smart-chain | ok | ok | ok | ok | ok | pruned | down | no |
| polygon | ok | ok | ok | ok | ok | key | key | no |
| arbitrum-one | ok | ok | ok | ok | ok | ok | no | no |
| optimism | ok | ok | ok | ok | ok | ok | key | no |
| avalanche-c | ok | ok | ok | ok | ok | ok | no | no |
| sonic | ok | ok | ok | ok | ok | ok | no | no |
| scroll | ok | ok | ok | ok | ok | ok | no | no |
| celo | ok | ok | ok | ok | ok | ok | key | no |
| mantle | ok | ok | ok | ok | ok | ok | key | no |
| zksync-era | ok | ok | ok | ok | ok | ok | ok | ok |
| unichain | ok | ok | ok | ok | ok | ok | key | no |
| ink | ok | ok | ok | ok | ok | ok | key | no |
| soneium | ok | ok | ok | ok | ok | ok | key | no |
| worldchain | ok | ok | ok | ok | ok | ok | key | key |
| rootstock | ok | ok | no | ok | ok | ok | no | no |
| fuse | ok | ok | ok | ok | ok | down | down | down |
| metis | ok | ok | ok | ok | ok | ok | no | no |
| flare | ok | ok | ok | ok | ok | down | no | no |
| manta-pacific | ok | ok | ok | ok | ok | ok | ok | ok |
| boba | ok | ok | ok | ok | ok | ok | key | key |
| shape | ok | ok | ok | ok | ok | ok | ok | ok |

- Reading: basic reads (code, storage, eth_call, gas) work on every enabled EVM network. Call/transaction tracing is served keylessly only on zkSync Era, Manta Pacific and Shape, so `/intel/execution` call traces stay provider-dependent elsewhere. BNB Smart Chain's public RPC has no archive state at −100k blocks; Rootstock refuses address-scoped `eth_getLogs`. `key` and `down` are point-in-time provider answers, not permanent properties.
- Tests: `tests/test_evm_capabilities.py` 8 passed (full node, pruned node without debug, malformed vs oversized >2 MB, rate limit / key / outage classification, missing block reference or sample transaction). Full backend suite 820 passed.

## 2026-12-10 — Rate-limit boundary across workers (Phase B A21, limiter part)

- Verified: sign-in throttling and lockouts live in SQLite (`auth_rate_limits`) and are shared across workers; the per-client API limiter (`RateLimitMiddleware`) is an in-memory deque per process. The Dockerfile starts `--workers 1`, so the deployed limit is as configured.
- `validate_runtime_config()` now warns in production when `WEB_CONCURRENCY` is above 1, stating that the effective API limit can multiply by the worker count; the security runbook records the boundary.
- Tests: `tests/test_hardening.py` 13 passed (unset, 1, 4 and non-numeric worker values).
- Remaining for A21: URL trust/egress and tenancy policy record, alert deduplication across workers, enterprise identity evaluation with the owner.

## 2026-12-10 — Compound V3 decoding observed on real Ethereum receipts (Phase B A11)

- `scripts/defi_live_check.py` now scans the six official Ethereum Comet markets in bounded 200-block windows and decodes up to two recent transactions (informational; the check's pass/fail rule is unchanged).
- First hosted observation, live smoke run 48403620509 on PR #245: 19 Comet logs in the first window; transactions `0xb94ba364…f019` and `0x0baf2ec6…ced1` decoded. Every Comet event was OFFICIAL CONTRACT / Compound. The USDC market's `baseToken()` read at the transaction block returned the USDC contract `0xa0b86991…eb48`, the USDT market's returned USDT `0xdac17f95…1ec7`; base amounts scaled as USDC/USDT and collateral as WBTC/WETH.
- This closes the "fixture evidence only" gap recorded for PR #239. Price-feed values (absorb events) were not present in this sample.

## 2026-12-10 — Dashboard provider URLs refuse local, private and metadata hosts (Phase B A21, URL trust part)

- Super Admins could save any `https://` provider URL, including `https://169.254.169.254` or `https://localhost`, which the server would then call. `PUT /api/v1/admin/providers/{key}` now refuses loopback, private, link-local, multicast, reserved, unspecified, CGNAT and IPv4-mapped forms of those, single-label and `.local`/`.internal`/`.lan`/`.home.arpa` host names, and URLs with embedded credentials.
- Operators can allow a self-hosted node on a private address with `AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS=1`; environment-set URLs stay operator-controlled. The check does not resolve DNS (documented in the security runbook).
- Tests: `tests/test_provider_config.py` 17 passed (12 refused hosts, credentials, public host and IP accepted, operator opt-in).

## 2026-12-10 — Opt-in pending (mempool) alerts for watched Bitcoin/Litecoin addresses (Phase B A16)

- New monitor rule `alert_pending` (default off; additive column migration). After the confirmed-history check, a Bitcoin or Litecoin watch reads the provider's mempool snapshot and raises one medium `pending_transaction` alert per new unconfirmed transfer (`pending:<txid>`, deduplicated by the existing `UNIQUE(watch_id, alert_type, tx_hash)`), honouring the direction rule and carrying the spent inputs for a lifecycle check. Snapshot failures are reported, never fail the watch; other networks report `not_supported`. Monitoring rules UI gains the toggle.
- This ports the intent of draft #77 onto the current monitoring and pending APIs.
- Tests: `tests/test_monitoring.py` (3 new: opt-in, dedup and inputs; direction filter and provider failure; unsupported network); monitoring UI regression and full backend suite passed.

## 2026-12-10 — DeFi token metadata read at the transaction block (Phase B A11)

- `EVMChain._token_meta_at(contract, block)` reads `decimals()`/`symbol()` at the transaction's block and falls back to the latest block when the provider cannot serve that state (for example BNB's pruned public RPC, see the A09 matrix), returning which block answered.
- DeFi receipt decoding uses it, so `tokens[<address>].read_at` states "transaction block" or "latest block"; the existing `_token_meta` callers (balance changes, approvals, history) are unchanged.
- Tests: `tests/test_defi.py` 20 passed (transaction-block read, pruned-node fallback, no block, and the recorded `read_at` in decoding); full backend suite passed.

## 2026-12-10 — Uniswap V4 pool lifecycle events (Phase B A11)

- DeFi decoding adds Uniswap V4 `Initialize`, `ModifyLiquidity` and `Donate` from `IPoolManager.sol` (Uniswap/v4-core `bea7f6d`); topic hashes match the published V4 events. `PoolId` decodes as bytes32, `Currency`/`IHooks` as addresses (address(0) = native currency), ticks and liquidity deltas as signed integers, `salt` as bytes32.
- A pool initialised with a non-zero hooks contract carries a `hooks_note`: hooks run custom code on swaps and liquidity changes and should be reviewed. Events from the official PoolManager are OFFICIAL CONTRACT; amounts stay raw because pool currencies are not resolved for later transactions.
- Tests: `tests/test_defi.py` 22 passed; full backend suite passed. This covers the event-decoding part of drafts #105/#106 on current main; bounded pool history (#107) remains open.

## 2026-12-10 — Bounded Uniswap V4 pool history (Phase B A11)

- `defi.v4_pool_history()` and `GET /api/v1/intel/defi/{network}/v4-pool/{pool_id}` read one pool's Initialize, ModifyLiquidity, Donate and Swap events from the official PoolManager (bundled pack, 12 networks), newest 1,000-block window first, within a 1,000–10,000 block budget and 200 events. Events are matched on the official manager address and the exact pool id; a failed window stops the scan with `complete_for_range: false` and the provider's error. Metered as a wallet search.
- `scripts/defi_live_check.py` takes a pool id from a recent Ethereum V4 swap and reads 2,000 blocks of its history (informational).
- Tests: `tests/test_defi.py` 26 passed (newest-first windows, official manager and exact pool only, lookalike and other pools ignored, failed window, event and block bounds, input validation, unsupported network, route metering); full backend suite 849 passed.
- First hosted observation, live smoke run 48409170261 on PR #251: Ethereum pool `0x883fe4b1…5100` (taken from a recent PoolManager swap), blocks 26,593,312–26,595,311 read completely in two windows: 170 events (168 swaps, 1 liquidity change, 1 initialize), no provider error, via the public Ethereum JSON-RPC.

## 2026-12-10 — Bounded Balancer V2 pool history (Phase B A11)

- Pool history is now protocol-driven (`defi.POOL_PROTOCOLS`): Uniswap V4 (PoolManager lifecycle and swaps) and Balancer V2 (`Swap` from the official Vault, 7 networks). New route `GET /api/v1/intel/defi/{network}/balancer-pool/{pool_id}`; same windows, budgets, metering and incompleteness rules as the V4 route.
- The live DeFi check reads 5,000 blocks of a Balancer pool taken from a recent Ethereum Vault swap (informational).
- Tests: `tests/test_defi.py` 27 passed (Vault and exact pool only, lookalike vault and other pools ignored, unsupported network and protocol); full backend suite 850 passed. Pool-balance changes (`PoolBalanceChanged`, dynamic arrays) are not decoded yet.
- First hosted observation, live smoke run 48411197124 on PR #252: Balancer V2 pool `0x3e5fa951…0052` on Ethereum, blocks 26,590,365–26,595,364 read completely: 46 swaps, no provider error. In the same run a busy Uniswap V4 pool hit the 200-event budget within one 1,000-block window and was correctly reported `complete_for_range: false` (truncated).

## 2026-12-10 — Balancer V2 pool balance changes (Phase B A11)

- DeFi decoding reads Balancer V2 `PoolBalanceChanged(bytes32,address,address[],int256[],uint256[])` (balancer-v2-monorepo `IVault.sol` at `e91a2b6`) with a bounded ABI reader: whole 32-byte words, offsets and lengths inside the data, at most 16 items, equal array lengths; anything else is not decoded. Fields: pool id, liquidity provider, tokens, signed deltas, protocol fee amounts and a join/exit/mixed direction.
- Balancer pool history now includes these liquidity changes with the swaps; the catalogue lists the event.
- Tests: `tests/test_defi.py` 34 passed (join, exit, mixed, five malformed encodings, length mismatch, pool history); full backend suite passed.

## 2026-12-10 — DeFi pool history card on the Explorer utilities page (Phase B A11)

- `frontend/poolhistory.js` adds a "DeFi pool history" card: protocol (Uniswap V4, Balancer V2), network, pool id and a 2,000/5,000/10,000-block budget. It shows events newest first in raw units, hooks notes, join/exit deltas, and states plainly when the range is incomplete (event limit or provider error).
- Protocol network lists mirror the official contracts in `official_defi.json`; `scripts/tests/test_pool_history_ui.cjs` (3 tests, in the frontend workflow) fails if they drift, and also checks the request route, incompleteness message, escaping and local pool-id validation.

## 2026-12-10 — Wallet-level DeFi protocol exposure (Phase B A11)

- Wallet profiles gain `defi_exposure`: counterparties carrying a `defi` label are grouped by protocol (entity) with interaction, in/out counts, assets and each contract's label and source link. The wallet page shows it as "DeFi protocol exposure (sample)".
- The note states the limits: retrieved sample only, direct transfers only (unlabelled routers, aggregators and pools are not counted), and no ownership or intent is implied.
- Tests: `tests/test_intel.py` 2 new (profile integration with a labelled counterparty; grouping, merging and non-DeFi labels ignored); full backend suite 859 passed.

## 2026-12-10 — Case intake from an address, hash or narrative (Phase B A18)

- `backend/app/case_intake.py`: `POST /api/v1/case-intake/preview` finds address- and transaction-hash-shaped tokens in pasted text (≤20,000 characters, ≤50 candidates, de-duplicated, offline) and lists the supported networks whose validators accept each one. `POST /api/v1/case-intake/case` opens a case, stores the text as an analyst note prefixed "Intake narrative (unverified, as provided)", and links only the selected references after server-side validation (wallet validator per network; transaction format per network family). The first selected wallet becomes the case subject.
- Claims in the text (for example "this address is sanctioned" or instructions aimed at the system) never become findings, risk or labels; they stay inside the unverified note.
- Cases page: a "Start a case from pasted text" panel (`frontend/caseintake.js`) with per-reference checkboxes and network choice.
- Tests: `tests/test_case_intake.py` 7 passed (ordered de-duplicated candidates with adversarial text, bounds, authentication, case creation with unverified note and validated links, three refused selections with no case created); `scripts/tests/test_case_intake_ui.cjs` 3 passed (in the frontend workflow); full backend suite passed.
- Remaining for A18: evidence report generation from intake candidates and deterministic exports.

## 2026-12-10 — Read-only EVM simulation (Phase B A10, owner-approved)

- Owner decision (chat, 2026-12-10 08:3x IST): build read-only simulation. `POST /api/v1/intel/execution/{network}/simulate` evaluates `{from, to, value, data, block, gas}` with `eth_call`, `eth_estimateGas` and, where available, `debug_traceCall` (callTracer with logs, reusing the bounded trace normaliser). Results are labelled "simulated (read-only prediction, not executed)"; reverts carry the decoded standard reason and the provider message; a provider outage is an error, never a revert; a missing tracer is stated. Calldata is not echoed back. Strict input validation (addresses, whole-byte hex, quantities, block tags, gas bounds; extra fields refused). Metered as a transaction search and audited.
- Capability matrix: `simulation` is now `provider_dependent` on EVM networks (non-EVM stays `not_supported`).
- Explorer utilities: "Simulate a call (read-only)" card (`frontend/simulate.js`).
- The live capability script records one simulation on Ethereum and zkSync Era (informational).
- Tests: `tests/test_execution_forensics.py` 14 passed (success with predicted token movement and no send methods, revert reason, missing tracer, block/gas forwarding, five invalid inputs, non-EVM, outage not a revert, route metering/audit/validation); `scripts/tests/test_simulate_ui.cjs` 3 passed; full backend suite 871 passed.
- This supersedes drafts #74, #93, #94 and #131, which the owner can close.

### 2026-12-10 · A18 analyst review of assistant findings
- New `backend/app/case_assistant.py` (run → stored proposal → analyst accept/reject) and `frontend/caseassistant.js` (case detail card "Assistant review").
- Safety: findings without evidence stay withheld; the client can only review stored finding IDs; provider failures are stored as failures, never as clean results; upstream text is bounded plain text; closed cases refuse runs and reviews; tenant/ownership enforced through `ensure_case`.
- Report: `assistant_reviews` section in JSON and PDF; `content_sha256` is stable across repeated exports.
- Tests: `backend/tests/test_case_assistant.py` (15), `scripts/tests/test_case_assistant_ui.cjs` (5).

### 2026-12-10 · Incident intelligence library (ports draft PR #103 onto current main)
- `backend/app/intel/incidents.py`: `GET /api/v1/intel/incidents` (network/address/tx hash/incident type, bounded pagination) over Super Admin-accepted public scam reports only. Reporter contact, narrative, claimed loss, reviewer identity and review notes are never returned; evidence URLs are limited to http(s), at most 10.
- Wallet profiles and transaction investigations gain `incident_matches` (subject, counterparties, parties, exact tx hash); UI panels on both pages.
- Tests: `backend/tests/test_incident_library.py` (10). PR #103's branch has no common history with main, so it was re-applied rather than merged; #103 can be closed after this merges.

### 2026-12-10 · A13 graph: 3D view, evidence digest, transfers CSV
- `frontend/src/flowgraph3d.js` → `frontend/flowgraph3d.bundle.js` (Three.js r187, MIT; `scripts/build_frontend.sh` now builds both bundles; the home-page bundle rebuilds byte-identical). Loaded only when the analyst presses **3D view**.
- `frontend/flow3d.js`: the 3D view draws the model the 2D canvas is showing (same filters, collapsed branches, bridge links); networks sit on separate depth planes. Clicking a node or edge opens the same evidence panel as 2D. Keyboard: address list to focus/select, arrow keys/+/−/Home on the focused view. Reduced motion: no damping, render on demand. No WebGL: a message points to the 2D canvas and table.
- Evidence digest (SHA-256 over addresses and per-connection sorted tx hashes) is shown under the canvas and written into the new **Transfers CSV** export (formula-safe cells, time-ordered, sources and retrieval time).
- Verified: headless Chromium (SwiftShader) renders the bundle, click selects the right node, `destroy()` removes the canvas; `scripts/tests/test_flow3d_ui.cjs` (3).
- Not done: live provider walkthrough of a real multi-hop case in production (needs a signed-in browser check after deploy).

### 2026-12-10 · A21 security boundaries policy record
- `docs/SECURITY_BOUNDARIES.md`: egress, user-supplied URLs, tenancy, roles/sessions, limiter across workers, alert deduplication, enterprise identity (owner decisions marked).
- `docs/EGRESS_HOSTS.txt`: reviewed list of the 140 external hosts the backend references; `test_security_boundaries.py` fails on unlisted or stale hosts.
- Fix: a Super Admin of another tenant could link (and read through the case report) another tenant's saved investigation; linking now requires the same tenant. Regression test added.
